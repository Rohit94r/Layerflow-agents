"""Banned-phrase scanner used by the quality gate: clichés and AI-tell phrases that make content read as machine-written
(bad for readers and for search). Add workspace-specific phrases with the quality gate's `extra_banned` setting."""

from __future__ import annotations

import re
from functools import lru_cache

DEFAULT_PHRASES: tuple[str, ...] = (
    "in today's fast-paced world",
    "in today's fast paced world",
    'game-changer',
    'game changer',
    'game-changing',
    'revolutionize',
    'revolutionise',
    'unlock the power',
    'delve',
    'tapestry',
    "it's important to note",
    'it is important to note',
    'in conclusion',
    "in today's digital age",
    'in an era of',
    'in the realm of',
    "let's dive in",
    'dive deep into',
    'deep dive into the world',
    'embark on a journey',
    'navigate the complexities',
    'navigating the complexities',
    'it goes without saying',
    'needless to say',
    'at the end of the day',
    'when all is said and done',
    'only time will tell',
    'the ever-changing landscape',
    'the ever-evolving landscape',
    'competitive landscape is evolving',
    'ever-evolving',
    'rapidly evolving landscape',
    'a testament to',
    'stands as a testament',
    'stands as a',
    'plays a pivotal role',
    'pivotal moment',
    'paradigm shift',
    'unprecedented times',
    'cutting-edge',
    'cutting edge',
    'state-of-the-art',
    'seamless',
    'seamlessly',
    'robust ecosystem',
    'the power of',
    'harness the power',
    'unleash the potential',
    'unlock the potential',
    'unlock new possibilities',
    'take it to the next level',
    'move the needle',
    'redefine the future',
    'shaping the future of',
    'the future is here',
    'synergy',
    'synergies',
    'leverage synergies',
    'holistic approach',
    'best-in-class',
    'world-class',
    'low-hanging fruit',
    'thought leadership',
    'value proposition that resonates',
    'shed light on',
    'sheds light on',
    'excited to share',
    'thrilled to announce',
    'thrilled to share',
    "i'm excited to",
    'humbled to announce',
    'without further ado',
)


def banned_phrases(extra: list[str] | None = None) -> list[str]:
    base = list(DEFAULT_PHRASES)
    for e in extra or []:
        e = e.strip().lower().replace("\u2019", "'")
        if e and e not in base:
            base.append(e)
    return base


@lru_cache(maxsize=512)
def _pattern(phrase: str) -> re.Pattern[str]:
    esc = re.escape(phrase).replace("'", "['\u2019]")
    return re.compile(r"(?<![\w])" + esc + r"(?![\w])", re.IGNORECASE)


def scan(text: str, phrases: list[str] | None = None) -> list[dict]:
    """Every banned phrase found in `text`, with its count."""
    hits = []
    for phrase in phrases or banned_phrases():
        n = len(_pattern(phrase).findall(text or ""))
        if n:
            hits.append({"phrase": phrase, "count": n})
    return hits
