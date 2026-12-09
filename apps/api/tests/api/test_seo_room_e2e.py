"""The SEO room end to end, through the real API, worker and agents on mocked websites: activate, read the site for local facts,
plan pages, find sources, write an evidence-backed article, review it, approve, publish through a signed webhook and verify
the live page. Mock model and mocked internet only; nothing here is product data."""

from __future__ import annotations

import pytest

from aentazo.platform.net import set_fetcher_factory
from tests.conftest import make_fetcher
from tests.fixtures.ops import HOOK_INBOX
from tests.fixtures.seo_site import TOPICS
from tests.harness_helpers import activate, pipeline_id

API = "/api/v1"


@pytest.fixture(autouse=True)
def _net():
    set_fetcher_factory(make_fetcher)
    HOOK_INBOX.clear()
    yield
    set_fetcher_factory(None)


async def test_content_team_runs_from_website_facts_to_a_published_verified_article(authed, worker):
    hook = (await authed.post(f"{API}/connections", json={"name": "Client site", "kind": "webhook",
                                                           "config": {"url": "https://live.example.com/hook", "secret": "s3cret"}})).json()
    report = await activate(authed, "seo", overrides={
        "keyword_locale": {"site_url": "https://facts.example.com", "cities": ["pune"], "courses": ["btech"],
                           "seed_templates": ["best {course} colleges in {city}"]},
        "topic_finder": {"feeds": [f"{TOPICS}/feed.xml"], "search_from_items": False, "min_fit": 0.3},
        "publisher_verifier": {"connections": [hook["id"]]},
        "blog_writer": {"min_words": 150, "max_words": 1600},
        "quality_fact_gate": {"min_words": 150},
    })
    run = (await authed.post(f"{API}/pipelines/{pipeline_id(report, 'seo_content_team')}/run")).json()
    await worker.drain()
    run = (await authed.get(f"{API}/runs/{run['id']}")).json()
    steps = {s["label"] if s.get("label") else s.get("agent_name"): s for s in run["steps"]}
    failed = [(k, s.get("error")) for k, s in steps.items() if s["status"] == "failed"]
    assert not failed, failed
    assert run["status"] == "awaiting_approval", run["status"]

    res = (await authed.get(f"{API}/teams/seo/results")).json()
    tables = {t["slug"]: t for t in res["tables"]}
    assert tables["seo-local-facts"]["rows"], "facts were read from the site"
    plan = tables["seo-page-plan"]["rows"]
    assert any(r["city"] == "pune" and not r["needs_data"] for r in plan), plan
    assert res["articles"], "an article was written"
    art = res["articles"][0]
    assert art["status"] == "draft" and art["words"] >= 150 and art["title_tag"] and art["images"] >= 1
    assert art["article_type"] and art["editorial"]["title_options"] and art["citability"] is not None
    assert not HOOK_INBOX, "nothing is published before approval"

    ok = await authed.post(f"{API}/runs/{run['id']}/approve")
    assert ok.status_code == 200, ok.text
    await worker.drain()
    run = (await authed.get(f"{API}/runs/{run['id']}")).json()
    assert run["status"] == "succeeded", [(s.get("agent_name"), s["status"], s.get("error")) for s in run["steps"]]
    item = (await authed.get(f"{API}/content/{art['id']}")).json()
    assert item["status"] == "published" and item["publications"][0]["status"] == "published"
    assert len(HOOK_INBOX) == 1
    live = {t["slug"]: t for t in (await authed.get(f"{API}/teams/seo/results")).json()["tables"]}["seo-live-checks"]
    assert live["rows"], "the live page was verified after publishing"


async def test_a_failed_quality_gate_is_explained_not_silent(authed, worker):
    """With the default 800-word minimum the thin mocked evidence cannot pass: the article is held back and Results says why."""
    hook = (await authed.post(f"{API}/connections", json={"name": "Client site", "kind": "webhook",
                                                           "config": {"url": "https://live.example.com/hook", "secret": "s3cret"}})).json()
    report = await activate(authed, "seo", overrides={
        "keyword_locale": {"site_url": "https://facts.example.com", "cities": ["pune"], "courses": ["btech"],
                           "seed_templates": ["best {course} colleges in {city}"]},
        "topic_finder": {"feeds": [f"{TOPICS}/feed.xml"], "search_from_items": False, "min_fit": 0.3},
        "publisher_verifier": {"connections": [hook["id"]]}})
    await authed.post(f"{API}/pipelines/{pipeline_id(report, 'seo_content_team')}/run")
    await worker.drain()
    art = (await authed.get(f"{API}/teams/seo/results")).json()["articles"][0]
    assert art["status"] == "draft" and any("words" in p for p in art["quality_problems"]), art["quality_problems"]
    assert not HOOK_INBOX


async def test_autopilot_goes_from_website_to_a_published_article_without_any_approval(authed, worker):
    """SEO Autopilot: audit + competitor check (side steps), keywords, topics, writing, images, SEO, AI editor, publish,
    live check and report in ONE run with nobody approving. The client sees the article as posted, with its image, and a
    plain step-by-step report."""
    hook = (await authed.post(f"{API}/connections", json={"name": "Client site", "kind": "webhook",
                                                           "config": {"url": "https://live.example.com/hook", "secret": "s3cret"}})).json()
    report = await activate(authed, "seo", overrides={
        "site_crawler": {"site_url": "https://facts.example.com"},
        "keyword_locale": {"site_url": "https://facts.example.com", "cities": ["pune"], "courses": ["btech"],
                           "seed_templates": ["best {course} colleges in {city}"]},
        "topic_finder": {"feeds": [f"{TOPICS}/feed.xml"], "search_from_items": False, "min_fit": 0.3},
        "publisher_verifier": {"connections": [hook["id"]]},  # its own setting still asks for approval: the workflow overrides it
        "blog_writer": {"min_words": 150, "max_words": 1600},
        "quality_fact_gate": {"min_words": 150},
    })
    run = (await authed.post(f"{API}/pipelines/{pipeline_id(report, 'seo_autopilot')}/run")).json()
    await worker.drain()
    run = (await authed.get(f"{API}/runs/{run['id']}")).json()
    failed = [(s.get("label"), s.get("error")) for s in run["steps"] if s["status"] == "failed"]
    assert run["status"] == "succeeded", (run["status"], failed)
    assert [s["label"] for s in run["steps"]][:2] == ["Audit your website", "Check your competitors"]
    assert run["steps"][0]["side_step"] and run["steps"][2]["items_in"] == run["steps"][0]["items_in"], \
        "the keyword step starts from the run input, not from the crawled pages"

    assert len(HOOK_INBOX) >= 1, "published with no human approval"
    changes = (await authed.get(f"{API}/teams/seo/changes")).json()["items"]
    # live_mismatch is still live (here the mocked site serves another host than the canonical): posted either way.
    posted = [c for c in changes if c["kind"] == "article" and c["state"] in ("published", "verified", "live_mismatch")]
    assert posted and posted[0]["image"], "the client sees the posted article with its image"

    rep = (await authed.get(f"{API}/teams/seo/report")).json()
    assert rep["run"]["id"] == run["id"] and rep["run"]["name"] == "SEO Autopilot"
    assert [s["name"] for s in rep["steps"]][-3:] == ["AI editor: publish or hold", "Publish and check the live page", "Report"]
    assert all(s["status"] in ("succeeded", "skipped") for s in rep["steps"]), rep["steps"]
    assert any(a["state"] in ("published", "verified", "live_mismatch") for a in rep["articles"])
