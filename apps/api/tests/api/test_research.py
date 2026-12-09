"""Web Scraper research, end to end through the API and worker on the mocked internet: the room asks first (questions +
suggested columns and searches), then one run searches the web (the server's SearXNG), reads the pages and fills a NEW table
with only the details asked for, each row with its source. The room's saved settings are not changed."""

from __future__ import annotations

import pytest

from aentazo.core.config import get_settings
from aentazo.platform.net import set_fetcher_factory
from tests.conftest import make_fetcher
from tests.fixtures.scraper_site import SEARX, SHOP

API = "/api/v1"


@pytest.fixture(autouse=True)
def _net(monkeypatch):
    set_fetcher_factory(make_fetcher)
    monkeypatch.setattr(get_settings(), "searxng_url", SEARX)
    yield
    set_fetcher_factory(None)


async def test_ask_first_then_collect_into_a_new_table(authed, worker):
    plan = (await authed.post(f"{API}/teams/scraper/research/plan", json={"request": "scraper shop products"})).json()
    keys = [q["key"] for q in plan["questions"]]
    assert keys[:4] == ["fields", "location", "max_results", "sites"], "the four standard questions are always asked"
    assert "kind" in keys and plan["source"] == "model", "plus the model's own follow-up question"
    assert plan["fields"] and plan["queries"]

    r = await authed.post(f"{API}/teams/scraper/research/start", json={
        "request": "scraper shop products", "fields": ["name", "price"], "max_results": 10, "queries": ["scraper shop products"],
        "answers": {"kind": "Both"}})
    assert r.status_code == 200, r.text
    started = r.json()
    assert started["queries"] == ["scraper shop products"], "'Both' adds nothing to the search"
    await worker.drain()
    run = (await authed.get(f"{API}/runs/{started['run_id']}")).json()
    assert run["status"] == "succeeded", [(s.get("label"), s["status"], s.get("error")) for s in run["steps"]]
    ds = (await authed.get(f"{API}/datasets/{started['dataset_id']}")).json()
    assert ds["name"].startswith("Research: ") and {"name", "price", "source_url"} <= {f["key"] for f in ds["fields"]}
    rows = (await authed.get(f"{API}/datasets/{started['dataset_id']}/records")).json()
    items = rows["items"] if isinstance(rows, dict) else rows
    data = [i.get("data") or i for i in items]
    assert {d["source_url"] for d in data} == {f"{SHOP}/product/1", f"{SHOP}/product/2"}, data
    assert all(d.get("price") not in (None, "") for d in data), data

    from aentazo.core.db import session_factory
    from aentazo.models import Agent
    from sqlalchemy import select

    async with session_factory()() as db:
        fe = (await db.execute(select(Agent).where(Agent.kind == "field_extractor"))).scalar_one()
        assert not (fe.config or {}).get("extract_fields"), "the room's saved settings are untouched"


async def test_research_needs_at_least_one_detail(authed):
    r = await authed.post(f"{API}/teams/scraper/research/start", json={"request": "anything", "fields": ["url"]})
    assert r.status_code == 422
