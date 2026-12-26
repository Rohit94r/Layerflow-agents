"""On-demand SEO tools through the real API with the mocked internet: quick audit of one URL, redirect migration plan (+ live
check) and PageSpeed/Lighthouse ingest."""

from __future__ import annotations

import pytest

from aentazo.platform.net import set_fetcher_factory
from tests.conftest import make_fetcher

API = "/api/v1"
SITE = "https://collegeapplier.example.com"


@pytest.fixture(autouse=True)
def _net():
    set_fetcher_factory(make_fetcher)
    yield
    set_fetcher_factory(None)


async def test_quick_audit_one_url_returns_standard_findings_and_what_it_did_not_check(authed):
    r = await authed.post(f"{API}/seo/quick-audit", json={"url": f"{SITE}/btech-colleges-in-mumbai"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] and d["status"] == 200 and d["indexability"]["verdict"] == "noindex"
    f = next(x for x in d["findings"] if x["check"] == "not_indexable")
    assert f["evidence"] and f["priority"] == "P2" and f["where"] and f["how_to_verify"] and f["assumption"] and "says nothing about" in f["outcome"]
    assert "Indexability matrix" in d["report"] and "internal links to this page" in d["not_checked"]


async def test_quick_audit_reports_errors_honestly(authed):
    missing = (await authed.post(f"{API}/seo/quick-audit", json={"url": f"{SITE}/old-page"})).json()
    assert missing["ok"] and missing["status"] == 404 and missing["findings"][0]["check"] == "broken"
    bad = await authed.post(f"{API}/seo/quick-audit", json={"url": "nodots"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_url"


async def test_redirect_plan_returns_map_rules_and_checks_the_live_site(authed):
    body = {"old_urls": [f"{SITE}/old/btech-colleges", f"{SITE}/nothing-like-it-xyz"], "new_urls": [f"{SITE}/btech-colleges", f"{SITE}/about"], "platform": "nextjs", "check_live": True}
    d = (await authed.post(f"{API}/seo/redirect-plan", json=body)).json()
    assert d["map"][0]["to"] == f"{SITE}/btech-colleges" and d["map"][0]["status"] == 301
    assert d["unmatched"][0]["from"].endswith("nothing-like-it-xyz")
    assert "permanent: true" in d["rules_text"] and d["platform"] == "nextjs"
    assert d["live"] and d["live_mismatches"], "the old URL is not redirecting yet, and the check says so"
    assert "Only the first 40" in d["live_note"]


async def test_perf_report_ingest_validates_input(authed):
    bad = await authed.post(f"{API}/seo/perf-report", json={"report": {"nothing": 1}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_report"
    ok = (await authed.post(f"{API}/seo/perf-report", json={"report": {"lighthouseResult": {"audits": {"unsized-images": {"score": 0, "title": "Unsized"}}}}})).json()
    assert ok["fixes"][0]["audit"] == "unsized-images" and "lab only" in ok["evidence_source"]
