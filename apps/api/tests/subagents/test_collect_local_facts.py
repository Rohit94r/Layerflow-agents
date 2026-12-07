"""local_facts: facts for a city come from the client's own pages, with evidence; nothing is estimated; a model value
is kept only when the page shows it; no site/city/dataset → skipped."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from aentazo.subagents.collect.local_facts import _visible, rule_facts
from tests.harness_helpers import agent_call, run_agent

PUNE = ("The total B.Tech fees are Rs. 1,80,000 per year. Placement rate of 87% was reported. Ranked NIRF 24 in engineering. "
        "Admission through JEE Main and MHT-CET.")


def test_rules_read_numbers_next_to_their_label():
    vals, ev = rule_facts(PUNE)
    assert vals["fees_total"] == 180000 and vals["placement_rate"] == 87 and vals["nirf_rank"] == 24
    assert "JEE MAIN" in vals["entrance_exams"] and "MHT-CET" in vals["entrance_exams"] and "JEE" not in vals["entrance_exams"]
    assert "1,80,000" in ev["fees_total"], "each value carries the sentence it came from"
    assert rule_facts("Visit our campus for more details about the colleges.")[0] == {}


def test_model_values_must_be_visible_in_the_page():
    assert _visible(180000, "Fees: 1,80,000") and _visible(1.8, "fees of 1.8 lakh")
    assert not _visible(250000, "Fees: 1,80,000"), "an invented number is dropped"
    assert _visible(["JEE", "CET"], "accepts jee and cet") and not _visible(["NEET"], "accepts jee")


async def test_local_facts_builds_records_for_cities_the_site_covers(tenant):
    cfg = {"site_url": "https://facts.example.com", "cities": ["pune", "mumbai"], "courses": ["btech"], "local_dataset": "ds-1"}
    async with agent_call(tenant, "local_facts", config=cfg, domain="facts.example.com") as call:
        item = FlowItem(title="seed")
        out = await run_agent(call, [item])
    assert out == [item], "items pass through unchanged"
    # Pune states fees, placement, rank and exams; Mumbai only names the course, so it stays below the doorway-page guard
    # (min 2 real fields) and no page is planned for it from this record.
    assert call.shared["local_facts"]["records"] == 2 and call.shared["local_facts"]["pages_read"] >= 2


async def test_local_facts_skips_without_dataset_or_cities(tenant):
    async with agent_call(tenant, "local_facts", config={"site_url": "https://facts.example.com", "cities": []}, domain="facts.example.com") as call:
        out = await run_agent(call, [FlowItem(title="seed")])
    assert len(out) == 1 and "local_facts" not in call.shared
