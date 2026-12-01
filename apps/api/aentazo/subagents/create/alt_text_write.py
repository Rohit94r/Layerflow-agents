"""alt_text_write: alt text for the chosen image of every slot (the first candidate).

The fast model writes one short, descriptive line from the image's own title/description and the article context
(it is told not to describe what it cannot know). Rules then clean it: at most 125 characters, no "image of" /
"picture of" opener, no template residue; without a usable answer the alt text is built from the slot's purpose
and the article keyword."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from aentazo.harness.context import AgentCall
from aentazo.seo.checklist import placeholders
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.services.text import truncate_words

ALT_MAX = 125
OPENER = re.compile(r"^\s*(an?\s+)?(image|picture|photo|photograph|graphic)\s+(of|showing)\s+", re.I)


class AltOut(BaseModel):
    alt: str = Field(min_length=3, max_length=300)


def clean_alt(text: str) -> str:
    t = OPENER.sub("", " ".join((text or "").split())).strip(" .\"'")
    t = re.sub(r"<[^>]+>", "", t)
    if placeholders(t):
        return ""
    t = truncate_words(t, ALT_MAX)
    return t[:1].upper() + t[1:] if t else t


def fallback_alt(purpose: str, keyword: str, title: str | None) -> str:
    base = (title or "").strip() or (purpose or "Illustration").strip()
    about = f" for an article about {keyword}" if keyword else ""
    return clean_alt(f"{base}{about}") or "Illustration"


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    written = fallback = 0

    async def describe(item: FlowItem) -> FlowItem:
        nonlocal written, fallback
        keyword = str(item.data.get("keyword") or "").strip()
        slots = {str(s.get("slot")): s for s in item.data.get("image_slots") or [] if isinstance(s, dict)}
        candidates = item.data.get("image_candidates") or {}
        for sid, cands in candidates.items():
            if not cands:
                continue
            chosen = cands[0]
            purpose = str((slots.get(sid) or {}).get("purpose") or "")
            context = f"{item.title}. {purpose}. Article keyword: {keyword}".strip()
            alt = ""
            try:
                out = await call.model(task="alt_text", schema=AltOut, max_tokens=120, temperature=0.1,
                                       prompt=("Write alt text (max 125 characters) describing what the image shows, for a screen reader. "
                                               f"Image title/description: {chosen.get('alt') or 'none'}\nArticle context: {context[:400]}\n"
                                               "Describe only what the title/description supports. Do not start with 'image of'."),
                                       context={"alt": chosen.get("alt"), "context": context})
                alt = clean_alt(out.alt)
            except RetryableError as exc:
                await call.log(f"Alt text model unavailable for slot {sid}: {str(exc)[:100]}", "warn")
            if alt:
                written += 1
            else:
                alt = fallback_alt(purpose, keyword, chosen.get("alt"))
                fallback += 1
            chosen["alt"] = alt
        item.data["image_candidates"] = candidates
        return item

    out = await call.for_each(items, describe, label="Alt text")
    await call.log(f"Alt text: {written} written, {fallback} from the image title/slot purpose")
    return out
