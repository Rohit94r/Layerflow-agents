"""Lead Generation Reporter ("lead_report"): lead_report_build → report_summarize → @self; counts come from the room's datasets."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.services.text import numbers_in
from tests.agents.seo_team_helpers import dataset_rows, make_dataset, run_team, team_context
from tests.subagents.test_plan_lead_report_build import SEEDED, room


async def with_reports(tenant, rows):
    cfg = await room(tenant, rows)
    d = next(d for d in get_registry().teams["leads"].datasets if d["slug"] == "lead-reports")
    cfg["reports_dataset"] = await make_dataset(tenant, "lead-reports", d["key_field"], [dict(f) for f in d["fields"]], [])
    return cfg


async def test_lead_report_saves_a_row_and_the_markdown(tenant):
    cfg = await with_reports(tenant, SEEDED)
    async with team_context(tenant, "lead_report", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    md = rctx.outputs["report"]
    assert md.startswith("# ") and "## Pending actions" in md and "1 hot lead(s) have no first name" in md
    assert "Total: **4** (2 hot, 1 warm, 1 cold)" in md
    rows = await dataset_rows(cfg["reports_dataset"])
    assert len(rows) == 1 and rows[0]["report_id"].startswith("lr_") and rows[0]["leads_total"] == 4 and rows[0]["hot"] == 2
    assert rows[0]["enrichment_coverage"] == 25.0 and rows[0]["outreach_sent"] == 2
    assert check_output(get_registry().get("lead_report"), out) == []
    narrative = md.split("\n")[2]
    assert numbers_in(narrative, significant_only=False) <= numbers_in(md, significant_only=False), "no invented number in the summary"


async def test_lead_report_on_an_empty_room_is_all_zeros(tenant):
    cfg = await with_reports(tenant, {})
    async with team_context(tenant, "lead_report", config=cfg, persist=True) as (rctx, config):
        out = await run_team(rctx, config, [])
    md = rctx.outputs["report"]
    assert "Total: **0** (0 hot, 0 warm, 0 cold)" in md and "Nothing is waiting." in md
    rows = await dataset_rows(cfg["reports_dataset"])
    assert len(rows) == 1 and rows[0]["leads_total"] == 0
    assert check_output(get_registry().get("lead_report"), out) == []


def test_lead_report_declares_every_dataset_setting():
    keys = {c["key"] for c in get_registry().get("lead_report").config}
    assert {"leads_dataset", "sources_dataset", "enrichment_dataset", "classifications_dataset", "campaigns_dataset", "messages_dataset",
            "proposals_dataset", "signals_dataset", "reports_dataset"} <= keys
