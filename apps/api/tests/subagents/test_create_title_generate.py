"""title_generate: the best honest headline wins by rules; clickbait, invented numbers and long titles lose."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.seo.checklist import contains_keyword
from aentazo.subagents.create.title_generate import score_title
from tests.agents.seo_create_helpers import EVIDENCE, KEYWORD, topic_item
from tests.harness_helpers import agent_call, run_agent

EV = "Fees are 180000. Placement rate is 87 percent."


def test_scoring_rules():
    assert score_title("BTech Colleges in Pune: A Practical Guide", "btech colleges pune", EV)[0] >= 90
    assert score_title("THE BEST BTECH COLLEGES IN PUNE EVER!!!", "btech colleges pune", EV)[0] == -1
    assert score_title("Top 99 BTech Colleges in Pune Today", "btech colleges pune", EV)[0] == -1, "number not in the evidence"
    assert score_title("BTech colleges in Pune with 87 percent placements", "btech colleges pune", EV)[0] > 0
    assert score_title("Studying engineering: a guide for students everywhere", "btech colleges pune", EV)[0] < 70, "keyword missing"
    assert score_title("x" * 80, "x", EV)[0] == -1


async def test_best_title_replaces_the_h1_and_options_are_kept(tenant):
    item = topic_item()
    item.data["evidence"] = [dict(e) for e in EVIDENCE]
    item.data["outline"] = {"h1": "Placeholder heading", "title_tag": "", "sections": [], "image_slots": [], "faq": []}
    async with agent_call(tenant, "title_generate", config={}) as call:
        out = await run_agent(call, [item])
    d = out[0].data
    assert contains_keyword(d["outline"]["h1"], KEYWORD) and len(d["outline"]["h1"]) <= 70
    opts = d["title_options"]
    assert len(opts) >= 3 and opts[0]["title"] == d["outline"]["h1"] and opts[0]["score"] == max(o["score"] for o in opts)
    assert any(o["score"] == -1 for o in opts), "the clickbait option was rejected, not chosen"
    assert call.shared["titles"][0]["chosen"] == d["outline"]["h1"]
    assert check_output(call.manifest, out) == []


async def test_items_without_an_outline_pass_through(tenant):
    item = topic_item()
    async with agent_call(tenant, "title_generate", config={}) as call:
        out = await run_agent(call, [item])
    assert out == [item] and "title_options" not in out[0].data
