"""Image SEO Auditor ("image_seo_auditor") as its whole team (url_source → page_fetch → image_audit → alt_text_write → @self) on the mocked
imgsite: each deliberate problem is found with a severity and a concrete fix, alt suggestions only where the rules asked, the report and
dataset are written."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.scraper_helpers import room_dataset
from tests.agents.seo_team_helpers import dataset_rows, run_team, team_context
from tests.fixtures.scraper_site import CDN, IMG


async def test_audits_the_own_site_with_fixes_and_alt_suggestions(tenant):
    ds = await room_dataset(tenant, "images", "images-audit")
    cfg = {"site_url": IMG, "audit_dataset": ds, "max_image_kb": 200}
    async with team_context(tenant, "image_seo_auditor", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config)
    by = {o.url: o.data for o in out}
    checks = {u: {i["check"] for i in d["issues"]} for u, d in by.items()}
    a = f"{IMG}/img/IMG_1234.jpg"
    assert {"poor_alt", "oversized", "generic_filename"} <= checks[a] and by[a]["severity"] == "major"
    assert by[f"{IMG}/img/logo.png"]["page_count"] == 2, "the same image on two pages is one finding"
    assert {"missing_alt", "missing_dimensions", "not_lazy_loaded"} <= checks[f"{IMG}/img/logo.png"]
    assert "alt_keyword_stuffing" in checks[f"{IMG}/img/stuffed.png"]
    assert "empty_alt" in checks[f"{CDN}/p/a.png"]
    assert checks[f"{IMG}/img/hero.webp"] == set() and by[f"{IMG}/img/hero.webp"]["severity"] == "ok"
    assert by[f"{IMG}/img/missing.png"]["severity"] == "critical" and "broken_image" in checks[f"{IMG}/img/missing.png"]
    assert all(i["fix"] for d in by.values() for i in d["issues"]), "every issue has a concrete fix"
    assert by[a]["suggested_alt"] and "suggested_alt" not in by[f"{IMG}/img/hero.webp"], "suggestions only where the rules found an alt problem"
    assert [s["key"] for s in rctx.step["substeps"]] == ["url_source", "page_fetch", "image_audit", "alt_text_write", "image_seo_auditor"]
    assert check_output(get_registry().get("image_seo_auditor"), out) == []
    report = rctx.outputs["report"]
    assert "Fix these first" in report and "Suggested alt" in report
    rows = {r["key"]: r for r in await dataset_rows(ds)}
    assert set(rows) == set(by) and "poor_alt" in rows[a]["issues"] and rows[a]["fixes"]


async def test_pages_outside_the_own_site_are_not_audited_and_empty_is_fine(tenant):
    cfg = {"site_url": "https://other-own.example.com", "start_urls": [f"{IMG}/"], "use_sitemap": False}
    async with team_context(tenant, "image_seo_auditor", config=cfg) as (rctx, config):
        assert await run_team(rctx, config) == []
