"""publish_dispatch: deliver approved content to the client's website and channels — after a human approved it.

1. Candidates = items whose content (content.list) is a draft or approved, and that the quality gate did not fail
   (flags quality_failed / duplicate / verify_failed, or data.quality.passed == false are skipped with a log line).
2. Connections = setting `connections`, else every publishing connection of the workspace (Next.js, WordPress,
   webhook, Ghost, Telegram, LinkedIn, X). None → a clear note, nothing is sent, the content stays approved.
3. `call.gate("publish")` pauses the run for approval unless the workspace switched that approval off. After the
   approval, drafts of this run are approved by the reviewer and published; a draft nobody approved never goes out.
4. publish.connection per item (delivery recorded on the content + webhook log); optional IndexNow notification.
item.data.publication = {results: [{connection, kind, status, url, error}], live_url}."""

from __future__ import annotations

import uuid
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.core.db import utcnow
from aentazo.platform.flow import FlowItem
from aentazo.platform.quality import hold_record, human_reviewed, min_score_from_settings, publish_decision
from aentazo.queue.jobs import RetryableError
from aentazo.services.fetcher import FetchError

SKIP_FLAGS = ("quality_failed", "duplicate", "verify_failed")


async def publishing_connections(tenant_id: uuid.UUID, ids: list[str]) -> list[dict[str, str]]:
    """[{id, name, kind}] of the named connections (this workspace only), or of every publishing connection."""
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.models import Connection
    from aentazo.platform.tools import TOOLS

    kinds = set(TOOLS["publish.connection"].requires_connection or [])
    async with session_factory()() as db:
        rows = list((await db.execute(select(Connection).where(Connection.tenant_id == tenant_id).order_by(Connection.created_at))).scalars())
    if ids:
        wanted = [str(i) for i in ids]
        rows = [c for c in rows if str(c.id) in wanted]
    else:
        rows = [c for c in rows if c.kind in kinds]
    return [{"id": str(c.id), "name": c.name, "kind": c.kind} for c in rows]


async def _hold_for_quality(call: AgentCall, it: FlowItem, c: dict[str, Any], threshold: int) -> bool:
    """The auto-publish rule: nobody reviews this item, so it goes out only with a quality score that meets the threshold.
    A lower or missing score is held for review with the exact reason (saved on the item, run log and dashboard)."""
    q = it.data.get("quality") if isinstance(it.data.get("quality"), dict) else (c.get("quality") if isinstance(c.get("quality"), dict) else {})
    if human_reviewed(q) or human_reviewed(c.get("quality")):
        return False
    score = q.get("score")
    decision = publish_decision(int(score) if isinstance(score, (int, float)) and not isinstance(score, bool) else None, threshold,
                                failed_checks=q.get("checks"))
    if decision["allowed"]:
        return False
    it.data["quality"] = {**q, "publish_hold": hold_record(decision, utcnow().isoformat())}
    await call.log(f"Held for review: '{it.title[:60]}'. {decision['reason']} To fix: {' '.join(decision['fixes'][:2])}", "warn")
    call.flag(it, "held_for_quality")
    return True


async def _record_hold(call: AgentCall, it: FlowItem, c: dict[str, Any], flags: list[str]) -> None:
    """An item the quality gate failed is held for review with the exact reason saved on it, so the dashboard can say why
    it was not published and what to fix (never a silent skip)."""
    q = it.data.get("quality") if isinstance(it.data.get("quality"), dict) else (c.get("quality") if isinstance(c.get("quality"), dict) else {})
    threshold = min_score_from_settings(getattr(call.tenant, "settings", None))
    raw = q.get("score")
    checks = [{**ch, "label": ch.get("label") or str(ch.get("detail") or ch.get("key"))} for ch in q.get("checks") or [] if isinstance(ch, dict)]
    decision = publish_decision(int(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None, threshold, failed_checks=checks)
    if decision["allowed"]:  # flagged by an earlier step (duplicate, failed verification) although the score is high enough
        decision = {**decision, "allowed": False, "code": "flagged",
                    "reason": f"Not published automatically: {', '.join(f.replace('_', ' ') for f in flags) or 'flagged by an earlier check'}.",
                    "fixes": ["Open the article, fix the flagged problem, then approve and publish it."]}
    hold = hold_record(decision, utcnow().isoformat())
    it.data["quality"] = {**q, "publish_hold": hold}
    await call.log(f"Held for review: '{it.title[:60]}'. {decision['reason']}", "warn")
    if c.get("id") and call.persist:
        await call.tool("content.hold", summary=lambda r: {"saved": r}, content_id=c["id"], hold=hold)


def _clean(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"connection_id": r.get("connection_id"), "connection": r.get("connection_name"), "kind": r.get("kind"),
             "status": r.get("status"), "url": r.get("url"), "error": r.get("error")} for r in results if isinstance(r, dict)]


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    content = {c["id"]: c for c in await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=1000)}
    candidates: list[tuple[FlowItem, dict[str, Any]]] = []
    for it in items:
        cid = it.content_id or it.data.get("content_id")
        c = content.get(str(cid)) if cid else None
        if c is None:
            continue
        if c["status"] == "published":
            pubs = [p for p in c.get("publications") or [] if isinstance(p, dict)]
            it.data["publication"] = {"results": _clean(pubs), "live_url": next((p.get("url") for p in pubs if p.get("status") == "published"
                                                                                  and p.get("url")), None)}
            continue
        bad = [f for f in SKIP_FLAGS if f in it.flags]
        if bad or (it.data.get("quality") or {}).get("passed") is False:
            q = it.data.get("quality") if isinstance(it.data.get("quality"), dict) else {}
            if human_reviewed(q) or human_reviewed(c.get("quality")):
                candidates.append((it, c))  # a person approved it themselves: their decision wins over the gate
                continue
            await _record_hold(call, it, c, bad)
            call.flag(it, "not_published")
            continue
        if c["status"] not in ("draft", "approved"):
            await call.log(f"Not published: '{it.title[:60]}' is {c['status']}", "warn")
            continue
        candidates.append((it, c))
    # With a human gate the reviewer decides (and sees the scores in the approval text); without one (auto-publish) the score decides.
    human_gate = call.primary.needs_approval("publish", call.config)
    if call.persist and not human_gate and candidates:
        threshold = min_score_from_settings(getattr(call.tenant, "settings", None))
        kept = []
        for it, c in candidates:
            if await _hold_for_quality(call, it, c, threshold):
                hold = (it.data.get("quality") or {}).get("publish_hold")
                if hold and c.get("id"):
                    await call.tool("content.hold", summary=lambda r: {"saved": r}, content_id=c["id"], hold=hold)
            else:
                kept.append((it, c))
        held = len(candidates) - len(kept)
        if held:
            call.notes.append(f"{held} item(s) held for review: quality score missing or below {threshold}")
        candidates = kept
    if not candidates:
        call.notes.append("Nothing to publish in this run")
        await call.log("Nothing to publish")
        return items

    conns = await publishing_connections(call.tenant.id, [str(x) for x in call.setting("connections", []) or []])
    if not conns:
        note = "No publishing connection configured: content stays approved, not published"
        call.notes.append(note)
        await call.log(note, "warn")
        for it, _c in candidates:
            it.data["publication"] = {"results": [], "live_url": None, "note": note}
        return items

    names = ", ".join(c["name"] for c in conns)
    if not await call.gate("publish", pending=len(candidates), what=f"publish {len(candidates)} item(s) to {names}"):
        return items

    # After approval the reviewer's decision is in the database: re-read the content status.
    content = {c["id"]: c for c in await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=1000)}
    live_urls: list[str] = []
    published = 0
    for it, c in candidates:
        await call.check_cancel()
        current = content.get(c["id"], c)
        if current["status"] not in ("approved", "published"):
            await call.log(f"'{it.title[:60]}' was not approved ({current['status']}): not published", "warn")
            call.flag(it, "not_published")
            continue
        results = await call.tool("publish.connection", summary=lambda r: {"deliveries": len(r)}, content_id=c["id"],
                                  connection_ids=[x["id"] for x in conns])
        clean = _clean(results or [])
        live = next((r["url"] for r in clean if r["status"] == "published" and r["url"]), None)
        it.data["publication"] = {"results": clean, "live_url": live}
        if live:
            live_urls.append(live)
        if clean and all(r["status"] == "failed" for r in clean):
            call.flag(it, "publish_failed")
        elif any(r["status"] == "published" for r in clean):
            published += 1
    key = str(call.setting("indexnow_key", "") or "").strip()
    if key and live_urls:
        try:
            await call.tool("indexnow.submit", summary=lambda r: r, urls=live_urls, key=key)
        except (FetchError, RetryableError, ValueError) as exc:
            await call.log(f"IndexNow notification failed: {exc}", "warn")
    await call.log(f"Published {published} of {len(candidates)} item(s) to {names}")
    return items
