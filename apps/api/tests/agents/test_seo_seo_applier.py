"""SEO Applier ("seo_applier") as its whole team: metadata by rules → code patch (snippet without a repository) → final
rule check. The metadata passes seo_rules; without a repository nothing is sent anywhere; with one, the diff waits for
approval (covered in tests/subagents/test_optimise_code_patch_build.py)."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.seo.meta import validate_seo
from aentazo.services.seo_rules import validate_meta, validate_title_tag
from aentazo.services.slug import validate_slug
from tests.agents.seo_create_helpers import SITE, TARGET, article_item, run_team, team
from tests.fixtures import seo_create as gh

CONFIG = {"site_url": SITE, "path_prefix": "/blog", "brand_name": "CollegeApplier"}


async def test_seo_applier_team_metadata_passes_the_rules(tenant):
    gh.GITHUB_CALLS.clear()
    step: dict = {}
    async with team(tenant, "seo_applier", config=CONFIG, step=step) as (rctx, cfg):
        out = await run_team(rctx, cfg, [article_item(with_seo=False)])
    data = out[0].data
    seo = data["seo"]
    assert validate_title_tag(seo["title_tag"], h1=seo["h1"], brand="CollegeApplier") == []
    assert validate_meta(seo["meta_description"]) == [] and validate_slug(seo["slug"]) == []
    assert seo["canonical_url"] == TARGET and validate_seo(seo, brand="CollegeApplier") == []
    assert data["seo_check"] == {"passed": True, "issues": [], "patch_status": "suggestion", "pr_url": None}
    assert data["patch"]["status"] == "suggestion" and "export const metadata" in data["patch"]["snippet"]
    assert gh.GITHUB_CALLS == [], "no repository connected: nothing is sent anywhere"
    assert [r["status"] for r in step["substeps"]] == ["succeeded", "succeeded", "succeeded"]
    assert check_output(get_registry().get("seo_applier"), out) == []


async def test_code_patch_step_switched_off_is_recorded(tenant):
    async with team(tenant, "seo_applier", config={**CONFIG, "substeps_off": ["code_patch_build"]}) as (rctx, cfg):
        out = await run_team(rctx, cfg, [article_item(with_seo=False)])
    assert out[0].data["patch"]["status"] == "skipped"
    assert check_output(get_registry().get("seo_applier"), out) == []
