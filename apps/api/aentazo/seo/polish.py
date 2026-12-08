"""Draft polish: remove invisible characters and AI-typical filler from the team's OWN drafts. Deterministic 1:1 swaps,
nothing is paraphrased or added, numbers are never touched.

Adapted from the MIT-licensed claude-seo project (AgriciDaniel/claude-seo, scripts/content_humanize.py): the idea, the
invisible-character classes and the conservative phrase table. See docs/platform/seo-playbooks.md for attribution.

Scope honesty: statistical watermarks live in word choice, not code points. Nothing here detects or removes them."""

from __future__ import annotations

import re
import unicodedata

PHRASES: tuple[tuple[str, str, str], ...] = (
    (r"\bdelve\s+deeper\s+into\b", "explore", "delve-deeper-into"),
    (r"\bdelve\s+into\b", "explore", "delve-into"),
    (r"\bin\s+the\s+ever-evolving\s+(?:landscape|world)\s+of\b", "in", "ever-evolving-landscape"),
    (r"\bever-evolving\b", "changing", "ever-evolving"),
    (r"\bnavigating\s+the\s+complexities\s+of\b", "handling", "navigating-complexities"),
    (r"\b(?:rich|intricate|complex)\s+tapestry\b", "range", "rich-tapestry"),
    (r"\btapestry\s+of\b", "range of", "tapestry-of"),
    (r"\bembark\s+on\s+a\s+journey\b", "begin", "embark-journey"),
    (r"\ba\s+testament\s+to\b", "evidence of", "testament-to"),
    (r"\ba\s+beacon\s+of\b", "a leader in", "beacon-of"),
    (r"\b(?:the\s+|a\s+)?cornerstone\s+of\b", "central to", "cornerstone-of"),
    (r"\bat\s+the\s+heart\s+of\b", "central to", "at-the-heart-of"),
    (r"\bin\s+(?:essence|conclusion|summary),\s*", "", "closing-filler"),
    (r"\bto\s+(?:summarize|summarise),\s*", "", "to-summarize"),
    (r"\bto\s+put\s+it\s+simply,\s*", "", "to-put-simply"),
    (r"\bin\s+a\s+nutshell,\s*", "", "in-a-nutshell"),
    (r"\bultimately,\s*", "", "ultimately"),
    (r"\bmoreover,\s*", "", "moreover"),
    (r"\bfurthermore,\s*", "", "furthermore"),
    (r"\bit'?s\s+(?:worth\s+noting|important\s+to\s+note)\s+that\b", "notably,", "worth-noting"),
    (r"\bby\s+leveraging\b", "by using", "by-leveraging"),
    (r"\bleverag(?:e|ing)\s+the\s+power\s+of\b", "using", "leverage-power"),
    (r"\bharness\s+the\s+power\s+of\b", "use", "harness-power"),
    (r"\bunlock\s+(?:the\s+(?:full\s+)?)?potential\b", "use", "unlock-potential"),
    (r"\ba\s+world\s+of\s+possibilities\b", "options", "world-of-possibilities"),
    (r"\b(?:elevate|transform)\s+your\b", "improve your", "elevate-your"),
    (r"\brevolutionize\s+the\s+way\b", "change how", "revolutionize"),
    (r"\bgame-?changer\b", "important change", "game-changer"),
    (r"\b(?:cutting-edge|state-of-the-art)\b", "modern", "cutting-edge"),
    (r"\bin\s+today'?s\s+(?:fast-paced|digital|competitive)\s+(?:world|age|landscape)\b", "today", "today-cliche"),
    (r"\bneedless\s+to\s+say,?\s*", "", "needless-to-say"),
    (r"\bat\s+the\s+end\s+of\s+the\s+day\b", "ultimately", "end-of-the-day"),
    (r"\bwhen\s+it\s+comes\s+to\b", "for", "when-it-comes-to"),
    (r"\bfirst\s+and\s+foremost,?\s*", "first, ", "first-and-foremost"),
    (r"\blast\s+but\s+not\s+least,?\s*", "finally, ", "last-but-not-least"),
    (r"\blet'?s\s+dive\s+(?:in|into)\b", "starting with", "lets-dive"),
    (r"\blet'?s\s+take\s+a\s+(?:closer|deeper)\s+look\b", "look at", "lets-look"),
)
_COMPILED = [(re.compile(p, re.I), r, label) for p, r, label in PHRASES]

# Zero-width and direction characters, hidden "tag" characters and exotic spaces.
_DELETE = {"­", "᠎", "​", "‎", "‏", "‪", "‫", "‬", "‭", "‮", "⁠", "⁡",
           "⁢", "⁣", "⁤", "⁦", "⁧", "⁨", "⁩", "ㅤ", "﻿", "ﾠ"}
_SPACES = {c: " " for c in "              "}
_GLUE = {"‌", "‍", "︎", "️"}  # real inside emoji sequences and many scripts: kept next to them


def _letter(ch: str) -> bool:
    """A letter of a script that really uses joiners (not plain ASCII, where a joiner is only hidden text)."""
    return bool(ch) and ord(ch) > 127 and unicodedata.category(ch).startswith("L")


def _emoji(ch: str) -> bool:
    return bool(ch) and (unicodedata.category(ch) == "So" or 0x1F000 <= ord(ch) <= 0x1FAFF or ch == "⃣")


def strip_invisible(text: str) -> tuple[str, int]:
    out: list[str] = []
    removed = 0
    for i, ch in enumerate(text):
        prev, nxt = (text[i - 1] if i else ""), (text[i + 1] if i + 1 < len(text) else "")
        if ch in _DELETE or 0xE0000 <= ord(ch) <= 0xE007F:
            removed += 1
        elif ch in _SPACES:
            out.append(_SPACES[ch])
            removed += 1
        elif ch in _GLUE:
            if (ch in ("‌", "‍") and (_letter(prev) or _letter(nxt))) or _emoji(prev) or _emoji(nxt):
                out.append(ch)
            else:
                removed += 1
        else:
            out.append(ch)
    return "".join(out), removed


def polish(text: str) -> tuple[str, dict[str, int]]:
    """(cleaned text, {label: count}); `invisible` counts removed characters. Markdown structure is kept."""
    changes: dict[str, int] = {}
    cleaned, invisible = strip_invisible(text)
    if invisible:
        changes["invisible"] = invisible
    for pattern, repl, label in _COMPILED:
        def sub(m: re.Match[str], repl: str = repl, label: str = label) -> str:
            changes[label] = changes.get(label, 0) + 1
            if not repl:
                return "\x00"  # a removed phrase: the next word may now start the sentence
            return repl[:1].upper() + repl[1:] if m.group(0)[:1].isupper() else repl

        cleaned = pattern.sub(sub, cleaned)
    cleaned = re.sub(r"(^|[.!?:]\s+|\n[#>*\-\d. ]*)\x00(\w)", lambda m: m.group(1) + m.group(2).upper(), cleaned)
    cleaned = cleaned.replace("\x00", "")
    cleaned = re.sub(r"(?<=\S)  +(?=\S)", " ", cleaned)
    cleaned = re.sub(r"(?<=\S) ([,.;:!?])", r"\1", cleaned)
    return cleaned, changes


def filler_count(text: str) -> int:
    return sum(len(p.findall(text)) for p, _, _ in _COMPILED)
