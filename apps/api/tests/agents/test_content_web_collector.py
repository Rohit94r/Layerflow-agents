"""Web Scraper (web_collector) as its whole team: url_collect → page_fetch → html_extract → ai_extract → @self.
Pages behind a robots.txt Disallow are never fetched; every record keeps its source URL."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.seo_team_helpers import dataset_rows, make_dataset, run_team, team_context
from tests.fixtures.ops import LEADS

RECORD_FIELDS = [{"key": "url", "label": "URL", "type": "url"}, {"key": "title", "label": "Title", "type": "text"},
                 {"key": "source_url", "label": "Source", "type": "url"}]


async def test_web_collector_reads_public_pages_with_sources(tenant):
    ds = await make_dataset(tenant, "web-records", "url", RECORD_FIELDS, [])
    cfg = {"start_urls": [f"{LEADS}/directory"], "max_urls": 10, "max_pages": 10, "records_dataset": ds}
    async with team_context(tenant, "web_collector", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    urls = [o.url for o in out]
    assert set(urls) == {f"{LEADS}/directory", f"{LEADS}/org/alpha", f"{LEADS}/org/beta"}
    assert not any("/private/" in u for u in urls), "robots.txt disallows /private: never fetched, never returned"
    assert all(o.data["source_url"] == o.url and o.data["fetched"] is True for o in out)
    assert "Skipped (blocked by robots.txt): **1**" in rctx.outputs["report"]
    rows = await dataset_rows(ds)
    assert {r["key"] for r in rows} == set(urls) and all(r["source_url"] == r["key"] for r in rows)
    rows_by_path = [s["key"] for s in rctx.step["substeps"]]
    assert rows_by_path == ["url_collect", "page_fetch", "html_extract", "ai_extract", "web_collector"]
    assert check_output(get_registry().get("web_collector"), out) == []
