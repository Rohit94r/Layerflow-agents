"""outline_build: H1 with the target keyword (max 70 chars), 4–7 sections tied to known evidence ids, image slots,
FAQ from evidence; a rule-based outline when the model cannot be used. Contract-valid."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.seo.checklist import contains_keyword, placeholders
from aentazo.subagents.create.outline_build import fallback_outline
from tests.agents.seo_create_helpers import EVIDENCE, KEYWORD, topic_item
from tests.harness_helpers import agent_call, run_agent


async def test_outline_has_keyword_h1_sections_with_known_evidence_and_slots(tenant):
    item = topic_item()
    item.data["evidence"] = [dict(e) for e in EVIDENCE]
    async with agent_call(tenant, "outline_build", config={"tone": "professional", "audience": "students"}) as call:
        out = await run_agent(call, [item])
    outline = out[0].data["outline"]
    assert outline["source"] == "model"
    assert contains_keyword(outline["h1"], KEYWORD) and len(outline["h1"]) <= 70
    assert 4 <= len(outline["sections"]) <= 7
    known = {e["id"] for e in EVIDENCE}
    assert all(set(s["evidence_ids"]) <= known for s in outline["sections"])
    assert any(s.get("local") for s in outline["sections"]), "a city section is planned because real local data exists"
    assert out[0].data["image_slots"] and out[0].data["image_slots"][0]["slot"] == "hero"
    assert all(set(f["evidence_ids"]) <= known for f in outline["faq"])
    assert not placeholders(outline["h1"] + " ".join(s["heading"] for s in outline["sections"]))
    assert call.rctx.model_calls == 1
    assert check_output(call.manifest, out) == []


async def test_no_city_section_without_local_data_and_rule_fallback(tenant):
    item = topic_item()
    item.data.pop("local_data")
    item.data["evidence"] = [dict(e) for e in EVIDENCE if e["kind"] == "source"]
    async with agent_call(tenant, "outline_build") as call:
        out = await run_agent(call, [item])
    assert not any(s.get("local") for s in out[0].data["outline"]["sections"])
    rules = fallback_outline(topic_item(), [dict(e) for e in EVIDENCE])
    assert contains_keyword(rules["h1"], KEYWORD) and len(rules["h1"]) <= 70
    assert 4 <= len(rules["sections"]) <= 7 and rules["image_slots"]
