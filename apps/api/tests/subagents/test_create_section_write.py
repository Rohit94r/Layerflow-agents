"""section_write: the article is written from the evidence only — keyword in the H1 and the first 100 words, every
number traceable, no template residue, length within range; an answer with an invented number is sent back."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.seo.checklist import NumberIndex, contains_keyword, evidence_corpus, first_words, h1_of, placeholders, plain, untraced_numbers
from aentazo.subagents.create.outline_build import fallback_outline
from aentazo.subagents.create.section_write import SectionOut, _problems
from aentazo.services.text import word_count
from tests.agents.seo_create_helpers import EVIDENCE, KEYWORD, topic_item
from tests.harness_helpers import agent_call, run_agent


async def test_section_writer_stays_inside_the_evidence(tenant):
    item = topic_item()
    item.data["evidence"] = [dict(e) for e in EVIDENCE]
    item.data["outline"] = {**fallback_outline(item, item.data["evidence"]), "source": "rules"}
    async with agent_call(tenant, "section_write", config={"min_words": 100, "max_words": 1600}) as call:
        out = await run_agent(call, [item])
    md = out[0].formats["article"]
    assert md.startswith("# ") and contains_keyword(h1_of(md) or "", KEYWORD)
    assert contains_keyword(first_words(md, 100), KEYWORD)
    assert untraced_numbers(md, evidence_corpus(out[0])) == []
    assert not placeholders(md)
    words = word_count(plain(md))
    assert 100 <= words <= 1600 and out[0].data["word_count"] == words
    assert "too_short" not in out[0].flags
    assert out[0].title == item.data["outline"]["h1"]
    assert check_output(call.manifest, out) == []


def test_invented_numbers_and_residue_are_sent_back():
    item = topic_item()
    item.data["evidence"] = [dict(e) for e in EVIDENCE]
    index = NumberIndex.of(evidence_corpus(item))
    bad = SectionOut(paragraphs=["Fees at every college in Pune fell to 999999 rupees this year, according to {city} reports."])
    problems = _problems(bad, index, [], KEYWORD)
    assert any("999999" in p for p in problems)
    assert any("residue" in p.lower() for p in problems)
    assert any(KEYWORD in p for p in problems)
    good = SectionOut(paragraphs=[f"This guide to {KEYWORD} uses the 12400 seats reported for the new session as its starting point."])
    assert _problems(good, index, [], KEYWORD) == []
