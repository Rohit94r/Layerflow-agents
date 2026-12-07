"""SEO Blog Writer (@self): final assembly checks after evidence → outline → sections → claim check, then the
article is saved as content (a draft when the workflow needs approval). Records data.blog for the run log:
H1, word count, keyword and which evidence the article actually used."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.seo.checklist import contains_keyword, first_words, h1_of, placeholders, plain
from aentazo.platform.flow import FlowItem
from aentazo.services.text import word_count


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    min_words = int(call.setting("min_words", 800))
    max_words = int(call.setting("max_words", 1600))
    saved = 0

    async def finish(item: FlowItem) -> FlowItem:
        nonlocal saved
        md = item.formats.get("article") or ""
        if not md.strip():
            raise ValueError("No article was written for this topic")
        keyword = str(item.data.get("keyword") or "").strip()
        h1 = h1_of(md) or item.title
        words = word_count(plain(md))
        problems = []
        if keyword and not contains_keyword(h1, keyword):
            problems.append("keyword missing from the H1")
        if keyword and not contains_keyword(first_words(md, 100), keyword):
            problems.append("keyword missing from the first 100 words")
        if not min_words <= words <= max_words:
            problems.append(f"{words} words (range {min_words}–{max_words})")
        residue = placeholders(f"{item.title}\n{md}")
        if residue:
            problems.append("template residue: " + ", ".join(residue))
            call.flag(item, "placeholder_text")
        claims = item.data.get("claims") or {}
        if claims.get("untraced"):
            problems.append("numbers not in the evidence: " + ", ".join(claims["untraced"][:5]))
        item.title = h1
        item.data["blog"] = {"h1": h1, "word_count": words, "keyword": keyword or None,
                             "evidence_ids_used": list(item.data.get("evidence_ids_used") or []),
                             "evidence_total": len(item.data.get("evidence") or []), "problems": problems}
        item.data["word_count"] = words
        if problems:
            await call.log(f"'{h1[:60]}' needs review: " + "; ".join(problems), "warn")
        await call.tool("content.save", item=item, summary=lambda cid: {"content_id": cid})
        saved += 1
        return item

    out = await call.for_each(items, finish, label="Blog")
    await call.log(f"{saved} article(s) ready" + (" (saved as drafts for approval)" if call.rctx.require_approval else ""))
    return out
