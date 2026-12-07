"""evidence_build: numbered facts from sources + one line per local record field; nothing invented; deterministic."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.platform.flow import FlowItem
from tests.harness_helpers import agent_call, run_agent

SOURCE = ("Pune has 45 engineering colleges offering B.Tech programmes. Fees at private colleges rose 12% this year. "
          "Students say the admission process is getting more competitive every single year in the city.")


def topic() -> FlowItem:
    return FlowItem(title="B.Tech colleges in Pune", data={
        "keyword": "btech colleges in pune",
        "sources": [{"url": "https://news.example.com/pune", "title": "Pune colleges", "text": SOURCE}],
        "local_records": [{"key": "Alpha Institute", "name": "Alpha Institute", "city": "Pune", "fees_total": 250000.0,
                           "placement_rate": 91.0, "courses": ["B.Tech", "MBA"], "source_url": "https://alpha.example.edu/fees"}],
    })


async def test_evidence_from_sources_and_local_records(tenant):
    async with agent_call(tenant, "evidence_build") as call:
        out = await run_agent(call, [topic()])
        again = await run_agent(call, [topic()])
    ev = out[0].data["evidence"]
    assert [e["id"] for e in ev] == [f"e{i}" for i in range(1, len(ev) + 1)]
    dataset_lines = [e for e in ev if e["kind"] == "dataset"]
    assert any("Total fees: 250000" in e["text"] and "250000" in e["numbers"] for e in dataset_lines)
    assert any("Placement rate (%): 91" in e["text"] for e in dataset_lines)
    assert all(e["source_url"] == "https://alpha.example.edu/fees" for e in dataset_lines)
    source_lines = [e for e in ev if e["kind"] == "source"]
    assert source_lines[0]["source_url"] == "https://news.example.com/pune" and source_lines[0]["numbers"]
    assert ev == again[0].data["evidence"]
    assert check_output(call.manifest, out) == []


async def test_item_without_any_evidence_is_flagged(tenant):
    async with agent_call(tenant, "evidence_build") as call:
        out = await run_agent(call, [FlowItem(title="Nothing here")])
    assert out[0].data["evidence"] == [] and "no_evidence" in out[0].flags
