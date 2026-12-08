"""SEO Blog Writer ("blog_writer") as its whole team: evidence → outline → sections → claim check → final checks.
Word count in range; keyword in the H1 and the first 100 words; every number traces to the evidence; no placeholder
text; nested sub-step rows in order; output contract holds."""

from __future__ import annotations

from aentazo.harness.contracts import check_output
from aentazo.harness.registry import get_registry
from aentazo.seo.checklist import contains_keyword, evidence_corpus, first_words, h1_of, placeholders, plain, untraced_numbers
from aentazo.services.text import word_count
from tests.agents.seo_create_helpers import KEYWORD, run_team, team, topic_item

CONFIG = {"min_words": 150, "max_words": 1600, "tone": "professional", "audience": "students and parents"}


async def test_blog_writer_team_writes_an_evidence_backed_article(tenant):
    step: dict = {}
    async with team(tenant, "blog_writer", config=CONFIG, step=step) as (rctx, cfg):
        out = await run_team(rctx, cfg, [topic_item()])
    assert len(out) == 1
    item = out[0]
    md = item.formats["article"]

    # structure + keyword placement
    h1 = h1_of(md)
    assert h1 and contains_keyword(h1, KEYWORD) and item.title == h1
    assert contains_keyword(first_words(md, 100), KEYWORD)
    # length within the configured range
    words = word_count(plain(md))
    assert 150 <= words <= 1600 and item.data["blog"]["word_count"] == words
    # evidence contract: every number in the article is in the evidence (sources + local data)
    assert item.data["evidence"] and untraced_numbers(md, evidence_corpus(item)) == []
    assert item.data["claims"]["untraced"] == [] and "untraced_numbers" not in item.flags
    assert any(n in md for n in ("760000", "12400")), "real figures from the evidence are used"
    # no template residue
    assert placeholders(f"{item.title}\n{md}") == [] and "placeholder_text" not in item.flags
    assert item.data["blog"]["problems"] == []
    # the editorial agents ran in order and left their decisions on the article
    assert item.data["brief"]["article_type"] == "best-of" and item.data["brief"]["has_information_gain"]
    assert item.data["title_options"][0]["title"] == item.title or item.title == h1
    assert 0 <= item.data["citability"]["score"] <= 100
    from aentazo.platform.content import editorial_notes

    notes = editorial_notes(item)
    assert notes["article_type"] == "best-of" and notes["title_options"] and "score" in notes["citability"]
    assert set(item.data["blog"]["evidence_ids_used"]) <= {e["id"] for e in item.data["evidence"]}

    # the run log shows the real team: nested rows in composition order, the claim check locked on
    rows = step["substeps"]
    reg = get_registry()
    expected = [s.use if s.use != "@self" else "blog_writer" for s in reg.composition_of("blog_writer")]
    assert [r["key"] for r in rows] == expected
    assert all(r["status"] == "succeeded" for r in rows)
    assert rows[[r["key"] for r in rows].index("section_write")]["model_calls"] >= 2
    assert check_output(reg.get("blog_writer"), out) == []


async def test_city_paragraph_only_with_real_local_data(tenant):
    item = topic_item()
    item.data.pop("local_data")
    async with team(tenant, "blog_writer", config=CONFIG) as (rctx, cfg):
        out = await run_team(rctx, cfg, [item])
    md = out[0].formats["article"]
    assert "Studying in Pune" not in md, "no city section without local data"
    assert "760000" not in md and untraced_numbers(md, evidence_corpus(out[0])) == []
