"""Mock model outputs for the Lead Generation Room's intelligence agents (tests and CI only).

    leadgen_rag_answer   rag_answer: extractive; the first sentence of the snippet that shares most words with the question
"""

from __future__ import annotations

import re
from typing import Any


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 3}


def rag_answer(c: dict[str, Any]) -> dict[str, Any]:
    q = _words(str(c.get("question") or ""))
    best, best_score = None, 0
    for s in c.get("snippets") or []:
        score = len(q & _words(str(s.get("text") or "")))
        if score > best_score:
            best, best_score = s, score
    if best is None:
        return {"answer": "", "sources": []}
    first = re.split(r"(?<=[.!?])\s", str(best["text"]).strip(), maxsplit=1)[0]
    return {"answer": first[:600], "sources": [str(best["id"])]}


TASKS = {"leadgen_rag_answer": rag_answer}
