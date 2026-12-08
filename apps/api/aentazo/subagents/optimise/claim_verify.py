"""claim_verify: every number in the article must trace to the evidence (evidence lines, the local dataset record in
any common written form, the source texts). Deterministic.

With repair on (the blog writer's default), a sentence carrying an untraced number is removed and listed; with
repair off (the quality gate's default) nothing is changed and the item is flagged `untraced_numbers`. Headings
are never rewritten: an untraced number in a heading always stays flagged for a human."""

from __future__ import annotations

import re

from aentazo.harness.context import AgentCall
from aentazo.seo.checklist import MD_IMAGE_RE, NumberIndex, evidence_corpus, untraced_numbers
from aentazo.platform.flow import FlowItem
from aentazo.services.text import numbers_in, sentences

SKIP_LINE = re.compile(r"^\s*(!\[|<|```|\|)")


def verify_markdown(md: str, index: NumberIndex, *, repair: bool) -> tuple[str, list[str], list[str]]:
    """(new markdown, removed sentences, untraced numbers left). Paragraph structure is kept."""
    removed: list[str] = []
    out_lines: list[str] = []
    for line in md.split("\n"):
        if not line.strip() or line.lstrip().startswith("#") or SKIP_LINE.match(line) or not repair:
            out_lines.append(line)
            continue
        prefix = re.match(r"^\s*(?:[-*+]\s+|\d+\.\s+)?", line).group(0)
        kept = []
        for s in sentences(line[len(prefix):]):
            if any(not index.traced(n) for n in numbers_in(s)):
                removed.append(s)
                continue
            kept.append(s)
        if kept:
            out_lines.append(prefix + " ".join(kept))
        # else: every sentence of the paragraph went, so the line goes too (blank separators collapse below)
    new = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines))
    return new, removed, untraced_numbers(new, index)


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    repair = bool(call.setting("claim_repair", True))
    total_removed = flagged = 0

    async def check(item: FlowItem) -> FlowItem:
        nonlocal total_removed, flagged
        fmt = "article" if item.formats.get("article") else ("blog_post" if item.formats.get("blog_post") else None)
        body = item.formats[fmt] if fmt else (item.text or "")
        data = item.data
        has_evidence = bool(data.get("evidence") or data.get("local_data") or data.get("sources"))
        corpus = evidence_corpus(item) if (has_evidence or fmt) else ""
        index = NumberIndex.of(corpus)
        before = sorted(numbers_in(MD_IMAGE_RE.sub(" ", body)))
        if not body.strip():
            data["claims"] = {"total": 0, "traced": 0, "removed": [], "untraced": [], "checked_against": "nothing to check"}
            return item
        if fmt is None and not has_evidence:
            # A plain draft with no evidence attached: its own text is the only source, so nothing can be traced
            # beyond it. Recorded honestly instead of pretending the numbers were verified.
            data["claims"] = {"total": len(before), "traced": 0, "removed": [], "untraced": [],
                              "checked_against": "no evidence supplied"}
            return item
        new, removed, left = verify_markdown(body, index, repair=repair and fmt is not None)
        untraced_before = untraced_numbers(body, index)
        if fmt and new != body:
            item.formats[fmt] = new
        data["claims"] = {"total": len(before), "traced": len(before) - len(untraced_before), "removed": removed[:50],
                          "untraced": left, "checked_against": "evidence" if has_evidence else "source text"}
        total_removed += len(removed)
        if left:
            flagged += 1
            call.flag(item, "untraced_numbers")
        elif "untraced_numbers" in item.flags:
            item.flags.remove("untraced_numbers")
        if removed and item.content_id:
            await call.tool("content.save", item=item, summary=lambda cid: {"content_id": cid})
        return item

    out = await call.for_each(items, check, label="Claim check")
    await call.log(f"Claims checked in {len(out)} item(s): {total_removed} unsupported sentence(s) removed, "
                   f"{flagged} item(s) still with untraced numbers")
    if total_removed:
        call.notes.append(f"Removed {total_removed} sentence(s) with numbers not found in the evidence")
    return out
