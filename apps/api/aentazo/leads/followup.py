"""Follow-ups and replies, from fixed rules (no model decides).

    classify_reply(text)   -> unsubscribe | out_of_office | not_interested | interested | question | unknown, with the phrase
    due_followups(...)     -> which sent first emails are due a bump (day 3) or a breakup (day 7), per lead, once each

Order of reply rules matters: an unsubscribe request always wins, then auto-replies, then a clear no, then interest, then a
question. A reply never changes a score; it changes the lead's status (do_not_contact, lost, replied) so the room stops
writing to people who said no. Idea (not code) from the instantly-autoreply and instantly-campaigns skills of
aiagentwithdhruv/skills (MIT, (c) 2026 Dhruv Tomar)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from aentazo.leads.outreach import message_id
from aentazo.leads.sources import parse_when

REPLY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("unsubscribe", ("unsubscribe", "remove me", "stop emailing", "stop sending", "do not contact", "don't contact", "dont contact",
                     "take me off", "opt out", "opt-out", "remove my email")),
    ("out_of_office", ("out of office", "out-of-office", "automatic reply", "auto-reply", "autoreply", "on leave until", "i am away",
                       "i'm away", "currently away", "will be back on")),
    ("not_interested", ("not interested", "no thanks", "no thank you", "not a fit", "not for us", "not relevant", "already have",
                        "we are all set", "we're all set", "not looking")),
    ("interested", ("interested", "tell me more", "let's talk", "lets talk", "book a call", "schedule a call", "send me details",
                    "send details", "sounds good", "yes please", "pricing", "quote", "proposal", "demo", "call me")),
)
FOLLOWUP_KINDS = ("bump", "breakup")
STATUS_FOR_REPLY = {"unsubscribe": "do_not_contact", "not_interested": "lost", "interested": "replied", "question": "replied"}


def classify_reply(text: str) -> tuple[str, str | None]:
    t = " ".join(str(text or "").lower().split())
    if not t:
        return "unknown", None
    for label, phrases in REPLY_RULES:
        for p in phrases:
            if re.search(rf"(?<![a-z]){re.escape(p)}(?![a-z])", t):
                return label, p
    if "?" in t:
        return "question", "?"
    return "unknown", None


def followup_message_id(lead_id: str, kind: str) -> str:
    return message_id(lead_id, f"followup_{kind}")


def due_followups(leads: list[dict[str, Any]], messages: list[dict[str, Any]], now: datetime, *, bump_days: int = 3,
                  breakup_days: int = 4, max_followups: int = 2) -> list[dict[str, Any]]:
    """[{lead_id, kind, due_since}] for open leads whose first email was SENT and who have not replied.
    bump = `bump_days` after the first email; breakup = `breakup_days` after the bump was sent. Each kind is made once."""
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    by_lead: dict[str, dict[str, dict[str, Any]]] = {}
    for m in messages or []:
        by_lead.setdefault(str(m.get("lead_id")), {})[str(m.get("kind"))] = m
    out = []
    for lead in leads or []:
        lid = str(lead.get("lead_id") or "")
        if not lid or str(lead.get("status") or "open") != "open" or str(lead.get("outreach_status") or "") != "sent":
            continue
        msgs = by_lead.get(lid, {})
        first = msgs.get("welcome") or msgs.get("campaign")
        first_at = parse_when((first or {}).get("sent_at"))
        if not first or first.get("status") != "sent" or first_at is None:
            continue
        bump = msgs.get("followup_bump")
        if bump is None and max_followups >= 1:
            if now >= first_at + timedelta(days=bump_days):
                out.append({"lead_id": lid, "kind": "bump", "due_since": (first_at + timedelta(days=bump_days)).isoformat()})
            continue
        bump_at = parse_when((bump or {}).get("sent_at"))
        if bump and bump.get("status") == "sent" and bump_at and max_followups >= 2 and "followup_breakup" not in msgs \
                and now >= bump_at + timedelta(days=breakup_days):
            out.append({"lead_id": lid, "kind": "breakup", "due_since": (bump_at + timedelta(days=breakup_days)).isoformat()})
    return out
