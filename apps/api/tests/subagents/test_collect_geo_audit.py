"""geo_audit: each AI crawler is judged by its own robots.txt rule; a JavaScript-only page is poor, a server-rendered one with
author, date and schema is ready; llms.txt is information only."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from aentazo.seo.geo import robots_access
from aentazo.subagents.collect.geo_audit import page_row, schema_types
from tests.harness_helpers import agent_call, run_agent

RICH = ("<html><head><script type='application/ld+json'>{\"@context\":\"https://schema.org\",\"@type\":\"Article\",\"author\":{\"@type\":\"Person\"}}"
        "</script></head><body><article><h1>Fees</h1><time datetime='2026-11-01'>1 Nov</time><p>By <a rel='author'>A. Writer</a></p>"
        "<h2>What are the fees?</h2><ul><li>One</li></ul>" + "<p>" + "word " * 320 + "</p></article></body></html>")
SPA = "<html><body><div id='root'></div><script>window.__DATA__ = 'lots of text '</script></body></html>"


def test_each_bot_is_judged_by_its_own_rule():
    rows = {r["bot"]: r["allowed"] for r in robots_access("User-agent: OAI-SearchBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n")}
    assert rows["OAI-SearchBot"] is False and rows["GPTBot"] is True and rows["Claude-SearchBot"] is True and rows["Googlebot"] is True
    assert all(r["allowed"] for r in robots_access(None)), "no robots.txt means open"


def test_pages_are_scored_by_visible_signals():
    good, bad = page_row("https://x/a", RICH), page_row("https://x/b", SPA)
    assert good["score"] >= 85 and good["status"] == "ok"
    assert bad["score"] < 40 and bad["status"] == "poor" and "raw HTML" in bad["recommendation"]
    assert schema_types(RICH) == ["Article", "Person"]


async def test_audit_reports_blocked_search_crawlers_and_pages(tenant):
    item = FlowItem(title="seed")
    async with agent_call(tenant, "geo_audit", config={"site_url": "https://geo.example.com"}, domain="geo.example.com") as call:
        call.scratch["html"] = {"https://geo.example.com/a": RICH, "https://geo.example.com/b": SPA}
        out = await run_agent(call, [item])
    assert out == [item]
    g = call.shared["geo"]
    assert g["pages"] == 2 and g["search_bots_blocked"] == ["OAI-SearchBot"] and g["poor_pages"] == 1
    assert any("OAI-SearchBot" in n for n in call.notes)
