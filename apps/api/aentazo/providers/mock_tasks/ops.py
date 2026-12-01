"""Mock model outputs for the collect / deliver / leads / client-desk agents (tests and CI only).

    ops_lead_reason   reason_write: one sentence from the computed breakdown; the category is echoed unchanged
    ops_brand_voice   onboarding: a tone description built only from words found in the page excerpt
"""

from __future__ import annotations

import re
from typing import Any


def lead_reason(c: dict[str, Any]) -> dict[str, Any]:
    breakdown = [str(b).rsplit(" (", 1)[0] for b in c.get("score_breakdown") or [] if not str(b).startswith("no scoring signal")]
    category = str(c.get("category") or "cold")
    reason = f"{category.capitalize()} lead because " + ("; ".join(breakdown[:3]) if breakdown else "no scoring rule matched") + "."
    return {"reason": reason[:300], "category": category}


TONE_WORDS = ("trusted", "expert", "friendly", "guidance", "personal", "transparent", "fast", "free", "verified", "students", "parents",
              "affordable", "premium", "helpful", "honest")


def brand_voice(c: dict[str, Any]) -> dict[str, Any]:
    text = str(c.get("text") or "").lower()
    found = [w for w in TONE_WORDS if re.search(rf"\b{w}\b", text)][:5]
    voice = ("Clear and helpful, written for students and parents" if not found
             else "Speaks in a " + ", ".join(found[:3]) + " voice to students and parents")
    return {"voice": voice[:280], "tone_words": found}


TASKS = {"ops_lead_reason": lead_reason, "ops_brand_voice": brand_voice}
