"""SEO Growth Advisor ("growth_advisor"): prioritised recommendations from REAL records only (audit, page plan, live
checks, content, a Search Console export). Every recommendation cites records that exist; no record → no
recommendation and no invented metric; nothing promises rankings."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.platform.catalog import AGENT_KINDS
from tests.agents.seo_team_helpers import SITE, make_content, make_dataset, run_team, team_context
from tests.harness_helpers import agent_call, run_agent

GSC_CSV = ("Query,Page,Clicks,Impressions,CTR,Position\n"
           f"btech colleges pune,{SITE}/btech-colleges-in-pune,3,120,2.5%,8.1\n"
           f"btech colleges pune,{SITE}/btech-colleges,1,40,2.5%,12.4\n"
           f",{SITE}/about,0,0,0%,\n")


def spec(slug: str) -> dict:
    return next(d for d in get_registry().teams["seo"].datasets if d["slug"] == slug)


async def seo_ds(tenant, slug: str, rows: list[dict]) -> str:
    s = spec(slug)
    return await make_dataset(tenant, slug, s["key_field"], s["fields"], rows)


async def setup_records(tenant) -> tuple[dict, set[str]]:
    audit = await seo_ds(tenant, "seo-audit", [
        {"url": f"{SITE}/old-page", "status": 404, "issues": ["broken"], "severity": "critical"},
        {"url": f"{SITE}/about", "status": 200, "issues": ["missing_meta", "missing_alt"], "severity": "major"},
    ])
    plan = await seo_ds(tenant, "seo-page-plan", [
        {"cluster_id": "pune-btech", "primary_keyword": "best btech colleges in pune", "city": "pune", "course": "btech",
         "target_url": f"{SITE}/btech-colleges-in-pune", "needs_data": False, "priority": 80, "missing_fields": []},
        {"cluster_id": "kolkata-btech", "primary_keyword": "best btech colleges in kolkata", "city": "kolkata", "course": "btech",
         "target_url": f"{SITE}/btech-colleges-in-kolkata", "needs_data": True, "priority": 30,
         "missing_fields": ["fees_total", "placement_rate"]},
    ])
    checks = await seo_ds(tenant, "seo-live-checks", [
        {"url": f"{SITE}/blog/btech-fees-in-pune", "http_status": 200, "passed": False, "mismatches": ["title differs from approved"]},
    ])
    kmap = await seo_ds(tenant, "seo-keyword-map", [])
    draft = await make_content(tenant, "Draft: btech fees in Pune", "A draft waiting for approval.", slug="draft-btech-fees-pune", status="draft")
    known = {f"seo-audit:{SITE}/old-page", f"seo-audit:{SITE}/about", "seo-page-plan:pune-btech", "seo-page-plan:kolkata-btech",
             f"seo-live-checks:{SITE}/blog/btech-fees-in-pune", f"content:{draft}", f"gsc:{SITE}/btech-colleges-in-pune",
             f"gsc:{SITE}/btech-colleges", f"gsc:{SITE}/about"}
    cfg = {"audit_dataset": audit, "page_plan_dataset": plan, "live_checks_dataset": checks, "keyword_map_dataset": kmap,
           "gsc_csv": GSC_CSV}
    return cfg, known


async def test_growth_advisor_cites_real_records_for_every_recommendation(tenant):
    cfg, known = await setup_records(tenant)
    async with agent_call(tenant, "growth_advisor", config=cfg) as call:
        out = await run_agent(call)
    assert out
    kinds = {o.data["kind"] for o in out}
    assert {"live", "audit", "data", "coverage", "content", "measurement"} <= kinds
    for o in out:
        assert o.data["evidence"], o.title
        for e in o.data["evidence"]:
            assert e["record"] in known, f"'{o.title}' cites {e['record']}, which is not a real record"
        assert 0 <= o.data["priority"] <= 100
    assert [o.data["priority"] for o in out] == sorted((o.data["priority"] for o in out), reverse=True)
    kolkata = next(o for o in out if o.data["kind"] == "data")
    assert "Kolkata" in kolkata.title
    assert "fees_total" in kolkata.title and "placement_rate" in kolkata.title
    assert any(o.data["kind"] == "measurement" and "btech colleges pune" in o.title for o in out), "cannibalisation from the export"
    report = call.rctx.outputs["report"]
    assert "does not predict rankings" in report
    assert "rank #" not in report.lower() and "guarantee" not in report.lower()
    assert check_output(get_registry().get("growth_advisor"), out) == []


async def test_growth_advisor_without_records_recommends_nothing(tenant):
    async with agent_call(tenant, "growth_advisor", config={}) as call:
        out = await run_agent(call)
    assert out == []
    assert "not enough data yet" in call.rctx.outputs["report"]


async def test_growth_advisor_runs_as_its_team(tenant):
    cfg, known = await setup_records(tenant)
    toggle = next((f for f in AGENT_KINDS["growth_advisor"].config_schema if f["key"] == "substeps_off"), None)
    if toggle and "report_summarize" in {o["value"] for o in toggle.get("options") or []}:
        cfg["substeps_off"] = ["report_summarize"]  # the narrative step is tested on its own; here only the advisor's items matter
    async with team_context(tenant, "growth_advisor", config=cfg) as (rctx, c):
        out = await run_team(rctx, c)
    assert out and all(o.data["evidence"] and all(e["record"] in known for e in o.data["evidence"]) for o in out)
    assert rctx.step["substeps"][0]["key"] == "growth_advisor" and rctx.step["substeps"][0]["status"] == "succeeded"
    assert rctx.step["team"]["shared"]["advisor"]["recommendations"] == len(out)
