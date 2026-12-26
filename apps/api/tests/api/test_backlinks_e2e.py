"""Backlink Watch end to end through the real API, queue and worker on the mocked DataForSEO host: connect, activate the
SEO room, run the weekly workflow, see the rows in the datasets, and take them away as CSV / Excel."""

from __future__ import annotations

import io

import pytest
from openpyxl import load_workbook

from aentazo.platform.net import set_fetcher_factory
from tests.conftest import make_fetcher
from tests.fixtures import dataforseo as fx
from tests.harness_helpers import activate, agent_id

API = "/api/v1"


@pytest.fixture(autouse=True)
def _net():
    set_fetcher_factory(make_fetcher)
    yield
    set_fetcher_factory(None)


async def _run(authed, worker, report) -> dict:
    # The room's Autopilot runs the Backlink Monitor as one of its steps; here the agent runs alone so the test stays about backlinks.
    made = await authed.post(f"{API}/pipelines", json={"name": "Backlink Watch", "require_approval": False, "trigger": {"type": "manual"},
                                                       "steps": [{"agent_id": agent_id(report, "backlink_monitor")}]})
    assert made.status_code in (200, 201), made.text
    run = (await authed.post(f"{API}/pipelines/{made.json()['id']}/run")).json()
    await worker.drain()
    return (await authed.get(f"{API}/runs/{run['id']}")).json()


async def test_backlink_watch_fills_datasets_and_exports(authed, worker):
    fx.CALLS.clear()
    made = await authed.post(f"{API}/connections", json={"name": "DataForSEO", "kind": "dataforseo",
                                                         "config": {"login": fx.LOGIN, "password": fx.PASSWORD}})
    assert made.status_code in (200, 201), made.text
    assert made.json()["status"] == "connected"
    tested = (await authed.post(f"{API}/connections/{made.json()['id']}/test", json={})).json()
    assert tested["ok"] and "4.25" in tested["detail"], tested

    report = await activate(authed, "seo", overrides={"backlink_monitor": {"target_domain": "mysite.example",
                                                                            "competitor_domains": ["rival-one.example", "rival-two.example"]}})
    run = await _run(authed, worker, report)
    assert run["status"] == "succeeded", [(s.get("label"), s["status"], s.get("error")) for s in run["steps"]]

    ds = {d["slug"]: d for d in (await authed.get(f"{API}/datasets")).json()["items"]}
    assert ds["seo-backlinks"]["record_count"] == 4 and ds["seo-link-targets"]["record_count"] == 2

    csv_text = (await authed.get(f"{API}/datasets/{ds['seo-link-targets']['id']}/export?format=csv")).content.decode("utf-8-sig")
    assert "edu-portal.example" in csv_text and "college-list.example" in csv_text
    xlsx = await authed.get(f"{API}/datasets/{ds['seo-backlinks']['id']}/export?format=xlsx")
    rows = list(load_workbook(io.BytesIO(xlsx.content)).active.iter_rows(values_only=True))
    assert {r[0]: r[1] for r in rows[1:]} == {"big-news.example": "healthy", "fresh-blog.example": "new", "spammy-links.example": "risky",
                                               "old-dir.example": "lost"}

    results = (await authed.get(f"{API}/teams/seo/results")).json()
    assert {t["slug"] for t in results["tables"]} >= {"seo-backlinks", "seo-link-targets"}


async def test_backlink_watch_without_dataforseo_succeeds_and_says_what_to_do(authed, worker):
    report = await activate(authed, "seo", overrides={"backlink_monitor": {"target_domain": "mysite.example"}})
    run = await _run(authed, worker, report)
    assert run["status"] == "succeeded"
    ds = {d["slug"]: d for d in (await authed.get(f"{API}/datasets")).json()["items"]}
    assert ds["seo-backlinks"]["record_count"] == 0, "nothing is invented when DataForSEO is not connected"
    assert "DataForSEO" in str(run), "the run says it needs the DataForSEO connection"


async def test_the_rooms_website_and_competitor_settings_reach_the_backlink_monitor(authed, worker):
    """No per-agent setup: the room's quick settings ("Your website", "Competitor domains for backlinks") are enough."""
    await authed.post(f"{API}/connections", json={"name": "DataForSEO", "kind": "dataforseo", "config": {"login": fx.LOGIN, "password": fx.PASSWORD}})
    report = await activate(authed, "seo")
    saved = await authed.put(f"{API}/teams/seo/settings", json={"values": {"website": "https://www.mysite.example",
                                                                            "backlink_competitors": ["rival-one.example", "rival-two.example"]}})
    assert saved.status_code == 200, saved.text
    run = await _run(authed, worker, report)
    assert run["status"] == "succeeded"
    ds = {d["slug"]: d for d in (await authed.get(f"{API}/datasets")).json()["items"]}
    assert ds["seo-backlinks"]["record_count"] == 4 and ds["seo-link-targets"]["record_count"] == 2
