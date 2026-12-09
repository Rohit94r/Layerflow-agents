"""Mock output for the Web Scraper's research planner (tests/CI only): columns and searches built from the request's own
words, one follow-up question. Deterministic."""

from __future__ import annotations

from typing import Any


def research_plan(c: dict[str, Any]) -> dict[str, Any]:
    req = str(c.get("request") or "").strip()
    low = req.lower()
    fields = ["name", "city", "fees", "website"] if "college" in low else ["name", "website"]
    return {"name": req[:60], "fields": fields, "queries": [req, f"best {req}"],
            "questions": [{"key": "kind", "question": "Government or private?", "suggestions": ["Both", "Government", "Private"]}]}


TASKS = {"research_plan": research_plan}
