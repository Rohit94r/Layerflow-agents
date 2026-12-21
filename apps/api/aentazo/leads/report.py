"""Lead Generation report numbers (deterministic: counts over the room's own datasets, nothing estimated).

`build_report(...)` takes the raw dataset rows (each already workspace-scoped by dataset.query) and the runs waiting for
approval, and returns the counts, the pending actions and the flat facts the report writer narrates."""

from __future__ import annotations

from collections import Counter
from typing import Any

ENRICH_FIELDS = ("email", "phone", "website", "industry", "company_size", "linkedin_url", "maps_url", "city")
# Sub-steps of the lead room that wait for a human before they act.
LEAD_GATED_KEYS = frozenset({"crm_push", "team_notify", "welcome_email_build", "campaign_build", "proposal_build", "telegram_notify",
                             "followup_send"})
LEAD_PRIMARIES = frozenset({"lead_scorer", "outreach_composer", "lead_finder", "lead_enricher", "lead_source_scout", "lead_report",
                            "lead_follow_up", "lead_maps_finder", "lead_intent_finder", "lead_email_verifier", "lead_research_brief",
                            "lead_onboarding"})


def _filled(v: Any) -> bool:
    return v not in (None, "", [], {})


def _ranked(counter: Counter) -> list[str]:
    return [f"{k}: {n}" for k, n in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))]


def pending_lead_runs(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs waiting for approval that belong to the lead room (a gated lead sub-step, or a lead primary agent's step)."""
    out = []
    for r in runs or []:
        step = r.get("paused_step") or {}
        waiting = [s.get("key") for s in step.get("substeps") or [] if s.get("status") == "awaiting_approval"]
        if any(k in LEAD_GATED_KEYS for k in waiting) or step.get("kind") in LEAD_PRIMARIES:
            out.append({"run_id": r.get("run_id"), "waiting": [k for k in waiting if k in LEAD_GATED_KEYS]})
    return out


def build_report(*, leads: list[dict[str, Any]], sources: list[dict[str, Any]], enrichment: list[dict[str, Any]],
                 classifications: list[dict[str, Any]], campaigns: list[dict[str, Any]], messages: list[dict[str, Any]],
                 proposals: list[dict[str, Any]], signals: list[dict[str, Any]], pending_runs: list[dict[str, Any]],
                 replies: list[dict[str, Any]] | None = None, onboarding: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    total = len(leads)
    replies, onboarding = replies or [], onboarding or []
    cat = Counter(str(r.get("category") or "") for r in leads)
    by_source = Counter(source_label(r) for r in leads)
    reply_kinds = Counter(str(r.get("intent") or "unknown") for r in replies)
    followups = [m for m in messages if str(m.get("kind") or "").startswith("followup_")]
    risky = sum(1 for r in leads if r.get("email_risk") == "high")
    by_owner = Counter(str(r.get("owner") or "unassigned") for r in leads)
    by_icp = Counter(str(r.get("icp_class") or "unclassified") for r in leads)
    enriched = [r for r in leads if _filled(r.get("enrichment_attempts")) or _filled(r.get("missing_fields"))]
    complete = [r for r in enriched if not _filled(r.get("missing_fields"))]
    per_field = {f: (round(100.0 * sum(1 for r in leads if _filled(r.get(f))) / total, 1) if total else 0.0) for f in ENRICH_FIELDS}
    coverage = round(100.0 * len(complete) / total, 1) if total else 0.0
    verified = sum(1 for r in leads if r.get("email_status") == "valid_mx")
    status = Counter(str(m.get("status") or "") for m in messages)
    hot = [r for r in leads if r.get("category") == "hot"]
    pend = pending_lead_runs(pending_runs)
    waiting_kinds = Counter(k for p in pend for k in p["waiting"])

    actions: list[str] = []

    def add(n: int, text: str) -> None:
        if n:
            actions.append(text.format(n=n))

    add(sum(1 for r in hot if not _filled(r.get("first_name"))), "{n} hot lead(s) have no first name")
    add(sum(1 for r in leads if r.get("category") in ("hot", "warm") and not _filled(r.get("email"))), "{n} hot/warm lead(s) have no email")
    add(sum(1 for r in hot if not _filled(r.get("outreach_status"))), "{n} hot lead(s) have no outreach yet")
    add(sum(1 for r in leads if _filled(r.get("email")) and r.get("email_status") in ("no_mx", "invalid_syntax")),
        "{n} lead(s) have an email that cannot receive mail")
    add(sum(1 for c in campaigns if c.get("status") == "draft"), "{n} campaign(s) are drafted and not created yet")
    add(status.get("draft", 0), "{n} outreach message(s) are drafts waiting to be sent")
    add(sum(1 for p in proposals if p.get("status") == "draft"), "{n} proposal(s) are drafted and not sent yet")
    add(sum(1 for s in signals if s.get("intent") == "high" and s.get("status") not in ("handled", "dismissed")),
        "{n} high-intent signal(s) to review")
    add(risky, "{n} lead(s) have an email likely to bounce: they will not be emailed")
    add(sum(1 for r in leads if str(r.get("status")) == "replied"), "{n} lead(s) replied: answer them")
    add(sum(1 for r in leads if str(r.get("status")) == "new"), "{n} lead(s) are still waiting for the next run to be enriched and scored")
    add(len(pend), "{n} run(s) wait for your approval" + (f" ({', '.join(f'{k} x{n}' for k, n in sorted(waiting_kinds.items()))})"
                                                          if waiting_kinds else ""))

    return {
        "leads_total": total, "hot": cat.get("hot", 0), "warm": cat.get("warm", 0), "cold": cat.get("cold", 0),
        "by_source": _ranked(by_source), "by_owner": _ranked(by_owner), "by_icp_class": _ranked(by_icp),
        "enrichment_coverage": coverage, "facts_known": round(sum(per_field.values()) / len(per_field), 1) if total else 0.0,
        "enrichment_per_field": per_field, "enriched_leads": len(enriched),
        "emails_verified": verified, "classified": len(classifications), "sources": len(sources),
        "enrichment_attempts_logged": len(enrichment),
        "outreach_drafted": status.get("draft", 0), "outreach_sent": status.get("sent", 0), "outreach_failed": status.get("failed", 0),
        "campaigns": len(campaigns), "proposals": len(proposals), "social_signals": len(signals),
        "pending_approvals": len(pend), "pending_actions": actions,
        "replies": len(replies), "replies_interested": reply_kinds.get("interested", 0) + reply_kinds.get("question", 0),
        "replies_unsubscribed": reply_kinds.get("unsubscribe", 0), "followups_drafted": sum(1 for m in followups if m.get("status") == "draft"),
        "followups_sent": sum(1 for m in followups if m.get("status") == "sent"), "onboarding_plans": len(onboarding),
        "email_high_risk": risky, "intent_leads": sum(1 for r in leads if r.get("intent") in ("high", "medium")),
        "summary": summary_line(total, cat, verified, len(pend), sum(1 for m in messages if m.get("status") == "sent")),
    }


def source_label(r: dict[str, Any]) -> str:
    """Where a lead came from, readable: 'maps (openstreetmap)', 'directory (directory.example.com)'."""
    from aentazo.leads.normalize import website_domain

    kind = str(r.get("source_type") or "").strip()
    if kind == "maps":
        return f"maps ({r.get('source') or 'listing'})"
    host = website_domain(r.get("source_url"))
    base = str(r.get("source") or "unknown")
    if kind and host:
        return f"{kind} ({host})"
    return kind or base


def summary_line(total: int, cat: Counter, verified: int, pending: int, sent: int) -> str:
    if not total:
        return "No leads yet: add Maps searches, directory pages or feeds and the room fills this table by itself."
    return (f"{total} lead(s): {cat.get('hot', 0)} hot, {cat.get('warm', 0)} warm, {cat.get('cold', 0)} cold; {verified} email(s) with a mail "
            f"server; {sent} outreach message(s) sent; {pending} run(s) waiting for your approval.")


def facts_of(rep: dict[str, Any]) -> dict[str, Any]:
    """Flat scalar facts for the report writer (it may only narrate these numbers)."""
    keys = ("leads_total", "hot", "warm", "cold", "enrichment_coverage", "emails_verified", "classified", "sources", "outreach_drafted",
            "outreach_sent", "campaigns", "proposals", "social_signals", "pending_approvals", "facts_known", "replies",
            "followups_sent", "onboarding_plans", "intent_leads", "email_high_risk")
    return {k: rep[k] for k in keys}


def markdown(rep: dict[str, Any]) -> str:
    L = ["## Leads", "", f"- Total: **{rep['leads_total']}** ({rep['hot']} hot, {rep['warm']} warm, {rep['cold']} cold)",
         f"- Facts known across all leads (email, phone, website, industry, size, LinkedIn, maps, city): **{rep['facts_known']}%**",
         f"- Leads with every fact known: **{rep['enrichment_coverage']}%**",
         f"- Emails with a mail server: **{rep['emails_verified']}**", f"- Classified: **{rep['classified']}**", ""]
    for title, key in (("By source", "by_source"), ("By owner", "by_owner"), ("By ICP class", "by_icp_class")):
        if rep[key]:
            L += [f"## {title}", ""] + [f"- {x}" for x in rep[key]] + [""]
    if rep["leads_total"]:
        L += ["## Enrichment coverage per field", ""] + [f"- {f.replace('_', ' ')}: {p}%" for f, p in rep["enrichment_per_field"].items()] + [""]
    L += ["## Outreach", "", f"- Drafted: **{rep['outreach_drafted']}** · sent: **{rep['outreach_sent']}** · failed: {rep['outreach_failed']}",
          f"- Campaigns: **{rep['campaigns']}** · proposals: **{rep['proposals']}** · intent signals: **{rep['social_signals']}**",
          f"- Waiting for approval: **{rep['pending_approvals']}**",
          f"- Replies: **{rep['replies']}** ({rep['replies_interested']} interested or asking, {rep['replies_unsubscribed']} unsubscribed) "
          f"· follow-ups: {rep['followups_drafted']} drafted, {rep['followups_sent']} sent · onboarding plans: **{rep['onboarding_plans']}**",
          f"- Leads with a public buying-intent signal: **{rep['intent_leads']}** · emails likely to bounce: {rep['email_high_risk']}", ""]
    L += ["## Pending actions", ""] + ([f"- {a}" for a in rep["pending_actions"]] or ["- Nothing is waiting."])
    return "\n".join(L).strip()
