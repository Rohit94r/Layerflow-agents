"""section_write: writes the article section by section with the writer model, from the evidence only.

Evidence contract: each section sees only its evidence lines; an answer that uses a number not in the evidence is
sent back for repair, and a section that still cannot be written cleanly falls back to its evidence sentences
verbatim (always grounded). The city section is written only when the item has real local data. Then rules
assemble and clean the article: "# H1", an intro with the keyword in the first 100 words, "## H2" sections, FAQ;
banned phrases swapped or removed, template residue removed, length kept within the configured range."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from pydantic import BaseModel, Field

from aentazo.core.config import get_settings
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.seo.checklist import (
    NumberIndex,
    contains_keyword,
    evidence_corpus,
    is_stuffed,
    placeholders,
    plain,
)
from aentazo.seo.meta import summary_from
from aentazo.services import banned as banned_mod
from aentazo.services.text import numbers_in, sentences, word_count
from aentazo.subagents.create.outline_build import evidence_of, has_local_data, keyword_of


class SectionOut(BaseModel):
    paragraphs: list[str] = Field(min_length=1, max_length=8)
    evidence_ids_used: list[str] = Field(default_factory=list, max_length=20)


def _problems(o: SectionOut, index: NumberIndex, phrases: list[str], keyword: str | None) -> list[str]:
    text = "\n".join(o.paragraphs)
    problems = []
    bad = sorted(n for n in numbers_in(text) if not index.traced(n))
    if bad:
        problems.append("Uses numbers that are not in the evidence: " + ", ".join(bad[:6]) + ". Use only numbers from the evidence.")
    found = placeholders(text)
    if found:
        problems.append("Remove template residue: " + ", ".join(found))
    hits = banned_mod.scan(text, phrases)
    if hits:
        problems.append("Do not use: " + ", ".join(h["phrase"] for h in hits[:5]))
    if keyword and not contains_keyword(" ".join(text.split()[:100]), keyword):
        problems.append(f"Mention '{keyword}' in the first sentence")
    if any(len(p.split()) < 8 for p in o.paragraphs):
        problems.append("Every paragraph needs at least one full sentence")
    return problems


def _clean(text: str, phrases: list[str]) -> tuple[str, list[str]]:
    """Banned phrases: safe one-for-one swaps first, then any sentence still carrying one is dropped. Template
    residue: the sentence is dropped. Deterministic."""
    notes: list[str] = []
    text, swaps = banned_mod.apply_replacements(text)
    notes += swaps
    kept = []
    for s in sentences(text):
        if banned_mod.scan(s, phrases):
            notes.append(f"Dropped a sentence with a banned phrase: {s[:60]}")
            continue
        if placeholders(s):
            notes.append(f"Dropped a sentence with template residue: {s[:60]}")
            continue
        kept.append(s)
    return " ".join(kept), notes


def fallback_paragraphs(evidence: list[dict[str, Any]]) -> list[str]:
    texts = [str(e["text"]).strip() for e in evidence if str(e.get("text") or "").strip()]
    return [" ".join(texts[i : i + 3]) for i in range(0, len(texts), 3)] or []


def assemble(h1: str, intro: list[str], sections: list[tuple[str, list[str]]], faq: list[dict[str, Any]]) -> str:
    parts = [f"# {h1}", "", *[p for para in intro for p in (para, "")]]
    for heading, paras in sections:
        if not paras:
            continue
        parts += [f"## {heading}", ""]
        for p in paras:
            parts += [p, ""]
    if faq:
        parts += ["## Frequently asked questions", ""]
        for f in faq:
            parts += [f"### {f['q']}", "", f["a"], ""]
    return "\n".join(parts).strip() + "\n"


def trim_to(md: str, max_words: int) -> tuple[str, int]:
    """Drop trailing paragraphs of the body (never the H1, the intro or a heading) until within max_words."""
    lines = md.split("\n")
    dropped = 0
    while word_count(plain("\n".join(lines))) > max_words:
        idx = next((i for i in range(len(lines) - 1, 2, -1) if lines[i].strip() and not lines[i].startswith("#")), None)
        if idx is None:
            break
        lines.pop(idx)
        dropped += 1
    out = re.sub(r"(^## [^\n]+\n+)(?=## |\Z)", "", "\n".join(lines), flags=re.M)  # headings left empty
    return re.sub(r"\n{3,}", "\n\n", out).strip() + "\n", dropped


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    min_words = int(call.setting("min_words", 800))
    max_words = int(call.setting("max_words", 1600))
    phrases = banned_mod.banned_phrases([str(p) for p in call.setting("banned_phrases", [])])
    tone = call.setting("tone", "professional")
    audience = call.setting("audience", "readers comparing their options")

    async def write(item: FlowItem) -> FlowItem:
        outline = item.data.get("outline")
        if not isinstance(outline, dict) or not outline.get("sections"):
            raise ValueError("No outline: the outline step must run before the section writer")
        evidence = evidence_of(item)
        by_id = {e["id"]: e for e in evidence}
        index = NumberIndex.of(evidence_corpus(item))
        keyword = keyword_of(item)
        local_ok = has_local_data(item)
        target_words = max(120, (min_words + max_words) // 2 // max(1, len(outline["sections"]) + 1))
        used: set[str] = set()
        notes: list[str] = []

        async def section(heading: str, purpose: str, ids: list[str], *, intro: bool) -> list[str]:
            ev = [by_id[i] for i in ids if i in by_id] or evidence[:4]
            prompt = "\n".join([
                f"ARTICLE: {outline['h1']}",
                f"SECTION: {'Introduction (no heading)' if intro else heading}",
                f"PURPOSE: {purpose or 'Explain this part clearly'}",
                f"TARGET KEYWORD: {keyword}" + (" (use it naturally in the first sentence)" if intro else " (do not repeat it)"),
                f"TONE: {tone} · AUDIENCE: {audience} · LENGTH: about {target_words} words",
                "EVIDENCE (the only facts and numbers you may use, copied exactly as written):",
                *[f"[{e['id']}] {e['text']}" for e in ev],
            ])
            ctx = {"heading": heading, "purpose": purpose, "intro": intro, "keyword": keyword, "target_words": target_words,
                   "evidence": [{"id": e["id"], "text": e["text"]} for e in ev], "city": item.data.get("city")}
            try:
                out = await call.model(task="seoc_section", prompt=prompt, schema=SectionOut, context=ctx, max_tokens=900,
                                       validate=lambda o: _problems(o, index, phrases, keyword if intro else None))
                paras = [" ".join(p.split()) for p in out.paragraphs if p.strip()]
                used.update(i for i in out.evidence_ids_used if i in by_id)
            except RetryableError as exc:
                notes.append(f"'{heading or 'intro'}' written from its evidence verbatim ({str(exc)[:80]})")
                paras = fallback_paragraphs(ev)
                used.update(e["id"] for e in ev)
            cleaned = []
            for p in paras:
                text, n = _clean(p, phrases)
                notes.extend(n)
                if text:
                    cleaned.append(text)
            return cleaned

        intro = await section("", "Introduce the topic and what the reader will learn", [e["id"] for e in evidence[:3]], intro=True)
        if keyword and not contains_keyword(" ".join(" ".join(intro).split()[:100]), keyword):
            intro.insert(0, f"This guide to {keyword} brings together what current sources and published figures show.")
            notes.append("Added a lead sentence with the target keyword")
        await call.check_cancel()
        todo = []
        for s in outline["sections"]:
            if s.get("local") and not local_ok:
                notes.append(f"Skipped '{s['heading']}': no local data for this city")
                continue
            todo.append(s)
        # Sections are independent: write them at the same time (bounded), keep the outline order.
        sem = asyncio.Semaphore(max(1, int(call.setting("parallel_calls", get_settings().agent_parallelism))))

        async def bounded(s: dict) -> list[str]:
            async with sem:
                return await section(s["heading"], s.get("purpose", ""), list(s.get("evidence_ids") or []), intro=False)

        try:
            async with asyncio.TaskGroup() as tg:  # one failing section cancels the others (no wasted model calls)
                tasks = [tg.create_task(bounded(s)) for s in todo]
        except* Exception as eg:
            raise eg.exceptions[0] from None
        bodies = [t.result() for t in tasks]
        written: list[tuple[str, list[str]]] = [(s["heading"], b) for s, b in zip(todo, bodies, strict=True)]
        faq = [f for f in outline.get("faq") or [] if not placeholders(f["q"] + f["a"])]
        md = assemble(outline["h1"], intro, written, faq)
        words = word_count(plain(md))
        if words > max_words and faq:
            md = assemble(outline["h1"], intro, written, [])
            words = word_count(plain(md))
            notes.append("Left out the FAQ to stay within the word limit")
        if words > max_words:
            md, dropped = trim_to(md, max_words)
            notes.append(f"Trimmed {dropped} paragraph(s) to stay within {max_words} words")
            words = word_count(plain(md))
        if words < min_words:
            call.flag(item, "too_short")
            notes.append(f"{words} words, below the {min_words}-word minimum: the evidence does not support a longer article")
        if is_stuffed(md, keyword):
            call.flag(item, "keyword_stuffed")
        item.formats["article"] = md
        item.title = outline["h1"]
        item.summary = summary_from(md)
        item.data["word_count"] = words
        item.data["evidence_ids_used"] = sorted(used)
        item.data["writing_notes"] = notes[:30]
        item.data.setdefault("keyword", keyword)
        if not item.data.get("tags"):
            item.data["tags"] = [t for t in (keyword, item.data.get("city"), item.data.get("course")) if t][:5]
        await call.log(f"'{item.title[:60]}': {words} words, {len(written)} section(s)" + (f"; {len(notes)} note(s)" if notes else ""))
        if notes:
            call.notes.append(notes[-1])
        return item

    return await call.for_each(items, write, label="Writing")
