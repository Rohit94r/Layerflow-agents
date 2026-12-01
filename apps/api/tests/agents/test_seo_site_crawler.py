"""Site Crawler & Auditor ("site_crawler") as its whole team (sitemap_read → page_fetch → @self) on the mocked
collegeapplier.example.com: every page audited, every finding has its URL + evidence, the 404 page and the broken link
to it are found, the noindex page is not indexable, alt coverage / hreflang / duplicate content are detected, and one
record per page lands in the audit dataset."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from tests.agents.seo_team_helpers import SITE, dataset_rows, make_dataset, run_team, team_context


def seo_dataset_spec(slug: str) -> dict:
    return next(d for d in get_registry().teams["seo"].datasets if d["slug"] == slug)


async def test_site_crawler_audits_every_page_with_url_and_evidence(tenant):
    spec = seo_dataset_spec("seo-audit")
    audit_ds = await make_dataset(tenant, "seo-audit", spec["key_field"], spec["fields"], [])
    async with team_context(tenant, "site_crawler", config={"audit_dataset": audit_ds, "max_pages": 50}, persist=True) as (rctx, cfg):
        out = await run_team(rctx, cfg)

    by_url = {o.data["url"]: o for o in out}
    expected = {f"{SITE}/", f"{SITE}/btech-colleges", f"{SITE}/btech-colleges-in-pune", f"{SITE}/btech-colleges-in-pune-copy",
                f"{SITE}/btech-colleges-in-mumbai", f"{SITE}/about", f"{SITE}/old-page"}
    assert set(by_url) == expected
    for o in out:
        assert o.data["url"].startswith(SITE)
        for f in o.data["findings"]:
            assert f["evidence"].strip(), f"{o.data['url']}: {f['check']} has no evidence"

    old = by_url[f"{SITE}/old-page"]
    assert "broken" in old.data["issues"] and old.data["severity"] == "critical"
    assert any(f["evidence"] == "HTTP 404" for f in old.data["findings"])
    home_broken = next(f for f in by_url[f"{SITE}/"].data["findings"] if f["check"] == "broken_links")
    assert "/old-page" in home_broken["evidence"] and "404" in home_broken["evidence"]

    mumbai = by_url[f"{SITE}/btech-colleges-in-mumbai"]
    assert mumbai.data["indexable"] is False
    assert any(f["check"] == "not_indexable" and "noindex" in f["evidence"] for f in mumbai.data["findings"])
    assert by_url[f"{SITE}/btech-colleges-in-pune"].data["indexable"] is True

    about = by_url[f"{SITE}/about"]
    assert {"missing_alt", "hreflang_invalid"} <= set(about.data["issues"])
    assert about.data["alt_coverage"] == 50.0
    assert "duplicate_content" in by_url[f"{SITE}/btech-colleges-in-pune-copy"].data["issues"]
    assert "duplicate_content" in by_url[f"{SITE}/btech-colleges-in-pune"].data["issues"]

    assert check_output(get_registry().get("site_crawler"), out) == []
    assert [r["status"] for r in rctx.step["substeps"]] == ["succeeded", "succeeded", "succeeded"]
    assert [r["path"] for r in rctx.step["substeps"]] == ["1.1", "1.2", "1.3"]
    assert "Site audit" in rctx.outputs["report"]

    rows = await dataset_rows(audit_ds)
    assert {r["key"] for r in rows} == expected, "one audit record per page, keyed by URL"
    assert next(r for r in rows if r["key"] == f"{SITE}/btech-colleges-in-mumbai")["indexable"] is False


async def test_site_crawler_without_dataset_still_reports(tenant):
    async with team_context(tenant, "site_crawler", config={"max_pages": 3}) as (rctx, cfg):
        out = await run_team(rctx, cfg)
    assert len(out) == 3, "max_pages caps the crawl (logged, never silent)"
    assert rctx.step["substeps"][-1]["note"] == "No audit dataset configured: findings are on this run only"
