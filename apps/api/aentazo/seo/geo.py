"""Answer-engine (GEO) readiness: deterministic checks for AI crawler access, server-rendered text and citable writing.

Ideas adapted from the MIT-licensed claude-seo project (AgriciDaniel/claude-seo, skills/seo-geo, seo-content). Scores are
HEURISTICS to prioritise work, never a prediction of citations or rankings (Google: optimising for AI features is still
SEO). `llms.txt` is reported for information only and carries no weight."""

from __future__ import annotations

import re
from typing import Any
from urllib.robotparser import RobotFileParser

from aentazo.seo.checklist import plain
from aentazo.seo.polish import filler_count
from aentazo.services.text import numbers_in, sentences

# (user-agent, what ITS access governs). Each claim is judged by its own bot only.
AI_BOTS: tuple[tuple[str, str, bool], ...] = (
    ("Googlebot", "Google Search, AI Overviews and AI Mode eligibility", True),
    ("OAI-SearchBot", "citations in ChatGPT Search", True),
    ("Claude-SearchBot", "citations in Claude's search features", True),
    ("PerplexityBot", "citations in Perplexity", True),
    ("GPTBot", "OpenAI model training only (not ChatGPT Search)", False),
    ("ClaudeBot", "Anthropic model training only (not Claude search)", False),
    ("Google-Extended", "Gemini/Vertex training and grounding (not Google Search inclusion)", False),
    ("CCBot", "Common Crawl training data", False),
)
ATTRIBUTION = re.compile(r"(?i)\b(according to|reported|reports|published|survey|study|data from|source:|as per|stated|announced)\b")
DATE = re.compile(r"(?i)\b(updated|published|as of|last reviewed)\b[^.\n]{0,25}\b(19|20)\d{2}\b|\b(19|20)\d{2}-\d{2}-\d{2}\b")
QUESTION_HEAD = re.compile(r"(?i)^(what|how|why|when|where|which|who|is|are|can|does|do|should)\b")


def robots_access(robots_text: str | None) -> list[dict[str, Any]]:
    """Per AI bot: can it fetch the home page under this robots.txt? No robots.txt means allowed."""
    rp = RobotFileParser()
    rp.parse((robots_text or "").splitlines())
    out = []
    for bot, governs, wants_open in AI_BOTS:
        allowed = rp.can_fetch(bot, "/") if robots_text else True
        out.append({"bot": bot, "allowed": allowed, "governs": governs, "search_bot": wants_open,
                    "advice": ("Allowed: good." if allowed else f"Blocked: {governs} will not include you.") if wants_open
                    else ("Your choice (licensing preference); it does not affect search visibility." )})
    return out


def server_rendered(html: str, min_words: int = 150) -> tuple[bool, int]:
    """Is the main text in the raw HTML? Many AI crawlers do not run JavaScript."""
    body = re.sub(r"(?is)<(script|style|noscript|template)\b.*?</\1>", " ", html or "")
    words = len(re.sub(r"<[^>]+>", " ", body).split())
    return words >= min_words, words


def citability(markdown: str) -> dict[str, Any]:
    """0-100 and the checks behind it, for an article in Markdown."""
    text = plain(markdown)
    body_lines = [ln for ln in (markdown or "").splitlines()]
    paras = [p.strip() for p in re.split(r"\n\s*\n", re.sub(r"(?m)^#.*$", "", markdown or "")) if len(p.split()) >= 5]
    first = paras[0] if paras else ""
    heads = [ln.lstrip("# ").strip() for ln in body_lines if re.match(r"^##\s", ln)]
    sents = sentences(text)
    numeric = [s for s in sents if numbers_in(s)]
    sourced = [s for s in numeric if ATTRIBUTION.search(s)]
    long_paras = [p for p in paras if len(sentences(p)) > 5]
    checks = [
        ("answer_first", "Opens with the answer in about 60 words or fewer", 0 < len(first.split()) <= 70, 20),
        ("clear_headings", "At least 3 descriptive H2 headings", len(heads) >= 3, 15),
        ("question_headings", "At least one question-style heading", any(QUESTION_HEAD.match(h) for h in heads), 10),
        ("figures", "Contains specific figures", len(numeric) >= 3, 15),
        ("figures_sourced", "Figures are attributed to a source", bool(numeric) and len(sourced) / len(numeric) >= 0.5, 15),
        ("dated", "States when the facts apply (a year or date)", bool(DATE.search(text)) or bool(re.search(r"\b(19|20)\d{2}\b", text)), 10),
        ("short_paragraphs", "Paragraphs are 5 sentences or fewer", not long_paras, 10),
        ("no_filler", "No AI filler phrases", filler_count(text) == 0, 5),
    ]
    score = sum(w for _, _, ok, w in checks if ok)
    return {"score": score, "checks": [{"key": k, "label": lbl, "ok": bool(ok)} for k, lbl, ok, _ in checks],
            "missing": [lbl for _, lbl, ok, _ in checks if not ok]}
