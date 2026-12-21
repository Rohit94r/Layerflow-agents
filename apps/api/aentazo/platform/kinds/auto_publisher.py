"""auto_publisher: deliver content items to the selected connections. With `require_approval` on the pipeline,
items whose content is still `draft` pause the run (`awaiting_approval`); approving them in Content resumes
the run here and only the not-yet-published items are delivered. Even when auto-publish is enabled, items with
a quality score below the auto-publish threshold (default 70, configurable, never lower than 70) or with no score at all are
held for review with the exact reason saved on the content item. Transient delivery failures are retried by
a `content_publish` job (30s, 2m, 10m)."""

from __future__ import annotations

import uuid
from typing import Any

from aentazo.core.db import session_factory, utcnow
from aentazo.models import ContentItem
from aentazo.platform.content import sync_content
from aentazo.platform.flow import FlowItem
from aentazo.platform.publishing import load_connections
from aentazo.platform.quality import DEFAULT_MIN_SCORE, hold_record, human_reviewed, min_score_from_settings, publish_decision
from aentazo.platform.runtime import AwaitingApproval
from aentazo.platform.tools import invoke

AUTO_PUBLISH_MIN_SCORE = DEFAULT_MIN_SCORE  # kept for importers; the live threshold is min_score_from_settings(tenant.settings)


def _quality(item: FlowItem, content: ContentItem) -> dict[str, Any]:
    quality = item.data.get("quality") if isinstance(item.data, dict) else None
    if not isinstance(quality, dict):
        quality = content.quality if isinstance(content.quality, dict) else None
    return quality if isinstance(quality, dict) else {}


def _quality_score(item: FlowItem, content: ContentItem) -> int | None:
    score = _quality(item, content).get("score")
    return int(score) if isinstance(score, (int, float)) and not isinstance(score, bool) else None


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    conn_ids: list[str] = cfg.get("connections") or []
    if not ctx.persist:
        await ctx.log(f"Dry run: would publish {len(items)} item(s) to {len(conn_ids)} connection(s)")
        return items
    for item in items:
        if not item.content_id:
            await sync_content(ctx, item)

    async with session_factory()() as db:
        conns = await load_connections(db, ctx.tenant.id, conn_ids)
        if len(conns) < len(conn_ids):
            await ctx.log(f"{len(conn_ids) - len(conns)} selected connection(s) no longer exist", "warn")
        if not conns:
            await ctx.log("No connections selected: content is kept in Content, ready to publish manually", "warn")

        threshold = min_score_from_settings(getattr(ctx.tenant, "settings", None))
        out: list[FlowItem] = []
        pending = published = failed = manual = held_for_quality = 0
        for item in items:
            await ctx.check_cancel()
            content = await db.get(ContentItem, uuid.UUID(item.content_id)) if item.content_id else None
            if content is None or content.status == "rejected":
                continue
            if content.status == "draft" and ctx.require_approval:
                pending += 1
                out.append(item)
                continue

            # Content made by an auto-publish run is created as "approved" (no human in the loop), so status alone does not
            # tell a reviewed item from an unreviewed one. A person's approval is recorded on the item (quality.reviewed_by);
            # without it the item goes out only with a quality score that meets the threshold. A missing score is held.
            q = _quality(item, content)
            if not human_reviewed(content.quality) and not human_reviewed(q):
                decision = publish_decision(_quality_score(item, content), threshold, failed_checks=q.get("checks"))
                if not decision["allowed"]:
                    held_for_quality += 1
                    content.quality = {**(content.quality if isinstance(content.quality, dict) else {}), **q,
                                       "publish_hold": hold_record(decision, utcnow().isoformat())}
                    await ctx.log(f"'{content.title[:60]}' held for review: {decision['reason']} To fix: {' '.join(decision['fixes'][:2])}", "warn")
                    out.append(item)
                    continue
            if conns:
                results = await invoke(ctx, "publish.connection", summary=lambda r: {"deliveries": len(r)},
                                       content_id=str(content.id), connection_ids=[str(c.id) for c in conns])
                for r in results:
                    if r["status"] == "published":
                        published += 1
                        await ctx.log(f"Published '{content.title[:60]}' to {r['connection_name']}" + (f": {r['url']}" if r["url"] else ""))
                    elif r["status"] == "manual":
                        manual += 1
                        await ctx.log(f"'{content.title[:60]}' prepared for manual posting on {r['connection_name']}")
                    else:
                        failed += 1
                        await ctx.log(f"'{content.title[:60]}' → {r['connection_name']} failed: {r['error']}", "error" if not r.get("retryable") else "warn")
                retry = [r for r in results if r["status"] == "failed" and r.get("retryable")]
                if retry:
                    await ctx.log(f"Retrying {len(retry)} delivery(ies) for '{content.title[:60]}' in the background")
            out.append(item)
        await db.commit()

    await ctx.log(
        f"Publisher: {published} published, {manual} manual, {failed} failed"
        + (f", {held_for_quality} held (score missing or below {threshold})" if held_for_quality else "")
        + (f", {pending} awaiting approval" if pending else "")
    )
    if pending or held_for_quality:
        raise AwaitingApproval(pending + held_for_quality)
    return out
