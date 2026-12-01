"""Review & Approval Assistant (review_assistant), the lead's own step, followed by report_summarize.

Read-only: gathers everything waiting for a human — runs paused for approval (with the paused step, its sub-steps and
the run's drafts) and drafts not attached to a waiting run — into one review card each: what is waiting, what changed,
the evidence behind it, the quality checklist and the exact approve / reject calls. The agent never approves anything."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem


def _evidence(data_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for it in data_items:
        for e in ((it.get("data") or {}).get("evidence") or [])[:10]:
            if isinstance(e, dict):
                out.append({"text": str(e.get("text") or "")[:240], "source_url": e.get("source_url"), "kind": e.get("kind")})
    return out[:20]


def _checklist(quality: dict[str, Any]) -> list[dict[str, Any]]:
    checks = quality.get("checks") if isinstance(quality, dict) else None
    return [c for c in checks if isinstance(c, dict)][:30] if isinstance(checks, list) else []


def _change(draft: dict[str, Any]) -> dict[str, Any]:
    """There is no stored earlier version of platform content: say so instead of inventing a diff."""
    published_before = any(isinstance(p, dict) and p.get("status") == "published" for p in draft.get("publications") or [])
    if published_before:
        return {"type": "update", "summary": "Update of content that was published before (the earlier text is not stored)"}
    return {"type": "new", "summary": "New content (no earlier version)"}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    cap = max(1, int(call.setting("max_cards", 50)))
    pending = await call.tool("runs.pending", summary=lambda r: {"runs": len(r)}, limit=cap)
    drafts = await call.tool("content.list", summary=lambda r: {"drafts": len(r)}, status="draft", limit=cap)
    cards: list[FlowItem] = []
    run_ids = {p["run_id"] for p in pending}
    for p in pending:
        step = p.get("paused_step") or {}
        logs = step.get("logs") or []
        waiting_sub = [s for s in step.get("substeps") or [] if isinstance(s, dict) and s.get("status") == "awaiting_approval"]
        what = (waiting_sub[0].get("note") if waiting_sub and waiting_sub[0].get("note") else None) or (
            logs[-1].get("message") if logs and isinstance(logs[-1], dict) else None) or f"{step.get('agent_name') or 'A step'} needs approval"
        checks = [c for d in p.get("drafts") or [] for c in _checklist(d.get("quality") or {})]
        cards.append(FlowItem(title=f"Waiting: {p.get('name') or 'Run'} — {step.get('label') or step.get('agent_name') or 'approval'}", data={
            "card": {
                "kind": "run", "run_id": p["run_id"], "name": p.get("name"), "created_at": p.get("created_at"), "waiting_for": what,
                "paused_step": step.get("agent_name") or step.get("label"),
                "substeps": [{"path": s.get("path"), "name": s.get("name"), "status": s.get("status"), "note": s.get("note")}
                             for s in step.get("substeps") or [] if isinstance(s, dict)],
                "drafts": [{"id": d["id"], "title": d.get("title"), "slug": d.get("slug"), "change": _change(d),
                            "seo": {k: (d.get("seo") or {}).get(k) for k in ("title_tag", "meta_description", "slug", "canonical_url")}}
                           for d in p.get("drafts") or []],
                "items": [{"title": i.get("title"), "url": i.get("url"), "flags": i.get("flags") or []} for i in p.get("items") or []][:20],
                "evidence": _evidence(p.get("items") or []), "checklist": checks,
                "approve_path": f"/api/v1/runs/{p['run_id']}/approve", "reject_path": f"/api/v1/runs/{p['run_id']}/reject",
            }}))
    for d in drafts:
        if d.get("run_id") in run_ids or len(cards) >= cap:
            continue
        cards.append(FlowItem(title=f"Draft: {d.get('title') or 'Untitled'}", data={"card": {
            "kind": "draft", "content_id": d["id"], "name": d.get("title"), "created_at": d.get("created_at"),
            "waiting_for": "A draft waits for approval in Content", "change": _change(d),
            "seo": {k: (d.get("seo") or {}).get(k) for k in ("title_tag", "meta_description", "slug", "canonical_url")},
            "evidence": [], "checklist": _checklist(d.get("quality") or {}),
            "approve_path": f"/api/v1/content/{d['id']}/approve", "reject_path": f"/api/v1/content/{d['id']}/reject",
        }}))
    call.shared["report_facts"] = {"runs_waiting": len(pending), "drafts_waiting": len(drafts)}
    await call.log(f"{len(pending)} run(s) and {len(drafts)} draft(s) wait for a human decision")
    return cards
