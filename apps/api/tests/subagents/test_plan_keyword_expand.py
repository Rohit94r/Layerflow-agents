"""keyword_expand: templates × cities × courses × modifiers, deduped and capped; free suggestions only when asked."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from tests.harness_helpers import agent_call, run_agent

CITIES = ["Mumbai", "Delhi", "Pune", "Bangalore", "Hyderabad", "Chennai", "Kolkata", "Jaipur", "Lucknow", "Indore"]
TEMPLATES = ["best {course} colleges in {city}", "top {course} colleges in {city}", "{course} fees in {city}", "{course} admission in {city}"]


async def test_keyword_expand_matrix_count_and_dedupe(tenant):
    cfg = {"seed_templates": [*TEMPLATES, "best {course} colleges in {city}"], "cities": [*CITIES, "pune"], "courses": ["btech"]}
    async with agent_call(tenant, "keyword_expand", config=cfg) as call:
        out = await run_agent(call)
    keywords = [o.data["keyword"] for o in out]
    assert len(keywords) == 40 and len(set(keywords)) == 40
    assert "btech fees in pune" in keywords and "best btech colleges in bangalore" in keywords
    pune = next(o for o in out if o.data["keyword"] == "btech fees in pune")
    assert pune.data["city"] == "pune" and pune.data["course"] == "btech" and pune.data["source"] == "template"
    blr = next(o for o in out if o.data["keyword"] == "best btech colleges in bangalore")
    assert blr.data["city"] == "bangalore"
    assert check_output(call.manifest, out) == []
    assert call.rctx.tool_calls == 0


async def test_keyword_expand_modifiers_cap_and_plain_templates(tenant):
    cfg = {"seed_templates": ["{modifier} mba colleges in {city}", "mba entrance exams"], "cities": ["pune", "delhi"],
           "modifiers": ["best", "top", "cheap"], "max_keywords": 4}
    async with agent_call(tenant, "keyword_expand", config=cfg) as call:
        out = await run_agent(call)
    assert len(out) == 4  # 6 modifier combinations + 1 plain template, capped at 4
    assert out[0].data["keyword"] == "best mba colleges in pune" and out[0].data["modifier"] == "best"
    assert any("cap" in log["message"].lower() for log in call.rctx.logs)


async def test_keyword_expand_suggestions_only_when_enabled(tenant):
    cfg = {"seed_templates": ["{course} colleges in {city}"], "cities": ["pune"], "courses": ["btech"], "use_autosuggest": True,
           "max_suggest_requests": 1}
    async with agent_call(tenant, "keyword_expand", config=cfg) as call:
        out = await run_agent(call)
    sources = {o.data["source"] for o in out}
    assert sources == {"template", "suggest"} and call.rctx.tool_calls == 1
    assert check_output(call.manifest, out) == []
