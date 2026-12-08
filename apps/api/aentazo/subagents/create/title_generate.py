"""title_generate: the headline for each article. The fast model proposes several titles; rules score every one and the
best wins, so a title is never chosen because the model liked it.

Rules (deterministic): contains every content word of the target keyword; 35-65 characters is the sweet spot (hard max
70); no template residue; no clickbait ("best ever", "you won't believe", all-caps, "!!"); any number in the title must
appear in the article's evidence (no invented figures); unique. The winner becomes the outline's H1 and title tag; all
candidates with their scores are kept in `item.data.title_options` for the Results sheet. If the model is unavailable
the outline's own H1 stays. Items pass through."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from aentazo.core.agent import AgentOutputError
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.seo.checklist import contains_keyword, headline_case, placeholders
from aentazo.services.text import numbers_in, truncate_words
from aentazo.subagents.create.outline_build import H1_MAX, evidence_of, keyword_of

CLICKBAIT = re.compile(r"(?i)\b(best ever|you won'?t believe|shocking|secret|mind[- ]blowing|guaranteed|number one|#1|100% sure|must[- ]see)\b|!{2,}|\?{2,}")


class TitleOption(BaseModel):
    title: str = Field(min_length=8, max_length=160)
    angle: str = Field(default="", max_length=60)


class TitlesOut(BaseModel):
    titles: list[TitleOption] = Field(min_length=1, max_length=10)


def score_title(title: str, keyword: str, evidence_text: str) -> tuple[int, list[str]]:
    """0-100 and the reasons points were lost; -1 with a reason when the title is unusable."""
    t = " ".join((title or "").split())
    why: list[str] = []
    if not t or placeholders(t):
        return -1, ["template residue"]
    if len(t) > H1_MAX:
        return -1, [f"{len(t)} characters (max {H1_MAX})"]
    if CLICKBAIT.search(t) or (len(t) > 12 and t.upper() == t):
        return -1, ["clickbait or shouting"]
    bad = [n for n in numbers_in(t) if n not in evidence_text]
    if bad:
        return -1, [f"number not in the evidence: {bad[0]}"]
    score = 100
    if not contains_keyword(t, keyword):
        score -= 40
        why.append("missing the target keyword")
    n = len(t)
    if n < 35:
        score -= min(25, 35 - n)
        why.append("short")
    elif n > 65:
        score -= min(20, (n - 65) * 4)
        why.append("may be cut off in search results")
    if t.count(":") > 1 or t.count("|") > 0:
        score -= 10
        why.append("too many separators")
    return max(0, score), why


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    n = max(2, int(call.setting("title_options", 6)))
    report: list[dict[str, Any]] = []

    async def one(item: FlowItem) -> FlowItem:
        outline = item.data.get("outline")
        if not isinstance(outline, dict) or not outline.get("h1"):
            return item
        keyword = keyword_of(item)
        evidence = evidence_of(item)
        ev_text = " ".join(str(e.get("text") or "") for e in evidence)
        cands: list[tuple[str, str]] = [(str(outline["h1"]), "outline")]
        try:
            prompt = "\n".join([
                f"TARGET KEYWORD: {keyword}", f"CURRENT HEADLINE: {outline['h1']}",
                f"AUDIENCE: {call.setting('audience', 'readers comparing their options')} · TONE: {call.setting('tone', 'professional')}",
                "EVIDENCE (the only facts a title may mention):", *[f"- {truncate_words(str(e['text']), 160)}" for e in evidence[:12]],
                "", f"Write {n} different headlines of 35-65 characters that contain the target keyword. Vary the angle "
                    "(informational, how-to, comparison, evidence). No clickbait; use a number only if the evidence has it.",
            ])
            out = await call.model(task="seoc_titles", prompt=prompt, schema=TitlesOut, max_tokens=500,
                                   context={"keyword": keyword, "h1": outline["h1"], "evidence": [e["text"] for e in evidence[:12]]})
            cands += [(o.title, o.angle or "model") for o in out.titles]
            source = "model"
        except (RetryableError, AgentOutputError, ValueError) as exc:
            source = "rules"
            await call.log(f"'{item.title[:50]}': kept the outline headline ({str(exc)[:100]})", "warn")
        options, seen = [], set()
        for title, angle in cands:
            t = " ".join(title.split()).strip(" .")
            if not t or t.lower() in seen:
                continue
            seen.add(t.lower())
            sc, why = score_title(t, keyword, ev_text)
            options.append({"title": t, "angle": angle, "score": sc, "notes": "; ".join(why)})
        options.sort(key=lambda o: (-o["score"], o["angle"] != "outline"))
        usable = [o for o in options if o["score"] >= 0]
        best = usable[0] if usable else None
        if best and best["title"] != outline["h1"]:
            outline["h1"] = best["title"]
            outline["title_tag"] = best["title"] if len(best["title"]) <= 60 else (outline.get("title_tag") or "")
        item.data["outline"] = outline
        item.data["title_options"] = options
        item.data["title_source"] = source
        report.append({"keyword": keyword, "chosen": (best or {}).get("title") or outline["h1"], "score": (best or {}).get("score"), "options": len(options)})
        return item

    out = await call.for_each(items, one, label="Titles")
    call.shared["titles"] = report
    await call.log(f"Headlines chosen for {len(report)} article(s)")
    return out
