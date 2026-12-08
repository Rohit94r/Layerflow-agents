"""Change Watcher (@self step): compare every watched page with its stored snapshot and record what changed.

The team before it chose the pages (url_source: the `start_urls` setting or the URLs of a dataset) and fetched them politely
(page_fetch). For each page this step takes the visible text (optionally only the part matched by `watch_selector`, with lines
matching `ignore_patterns` such as timestamps left out), a fingerprint, the title, the h1-h3 headings and the price-like numbers
(a currency symbol or code next to a number, plus schema.org offers). It then compares them with the snapshot stored in the
snapshots dataset:

  first time seen        baseline: the snapshot is stored, nothing is reported as a change
  same fingerprint       unchanged: only `last_checked` moves
  different              a change record (changes dataset): type (price / title / headings / content), a one-line summary, the added
                         and removed text, old and new values, when. Fewer than `min_changed_lines` text changes and nothing else =
                         noise: the snapshot is refreshed, no change is reported
  404 / 410              a "removed" change, once. Timeouts and 5xx are not changes: they are logged and the snapshot is kept.

The snapshot keeps the page's lines (compressed) so the next run can say exactly which text appeared and disappeared. Items go on to
`change_notify`, which tells people through a connection after the approval the workspace requires."""

from __future__ import annotations

from collections import Counter
from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import RetryableError
from aentazo.scraper import text as T

REMOVED = (404, 410)
TYPE_ORDER = ("price", "title", "headings", "content", "removed")


def _join(values: list[str]) -> str:
    return " | ".join(values) if values else "(none)"


def _split(raw: Any) -> list[str]:
    s = str(raw or "")
    return [] if s in ("", "(none)") else [p.strip() for p in s.split(" | ")]


def describe(old: dict[str, Any], new: dict[str, Any], d: dict[str, Any] | None) -> dict[str, Any] | None:
    """The change between two snapshots (dicts of title, headings, prices, lines), or None when nothing worth reporting differs."""
    parts: list[str] = []
    types: list[str] = []
    old_v: dict[str, str] = {}
    new_v: dict[str, str] = {}
    price_add, price_gone = T.diff_sets(old["prices"], new["prices"])
    if price_add or price_gone:
        types.append("price")
        parts.append(f"Price changed: {_join(price_gone)} → {_join(price_add)}")
        old_v["price"], new_v["price"] = _join(old["prices"]), _join(new["prices"])
    if old["title"] != new["title"] and (old["title"] or new["title"]):
        types.append("title")
        parts.append(f"Title changed: “{old['title'] or ''}” → “{new['title'] or ''}”")
        old_v["title"], new_v["title"] = old["title"] or "", new["title"] or ""
    h_add, h_gone = T.diff_sets(old["headings"], new["headings"])
    if h_add or h_gone:
        types.append("headings")
        parts.append("Headings: " + "; ".join(x for x in ([f"+ {T.excerpt(h_add, 3, 80)}"] if h_add else []) + ([f"− {T.excerpt(h_gone, 3, 80)}"] if h_gone else [])))
        old_v["headings"], new_v["headings"] = _join(old["headings"]), _join(new["headings"])
    if d and d["changed_lines"]:
        if not types:
            types.append("content")
            old_v["content"], new_v["content"] = f"{len(old['lines'])} text blocks", f"{len(new['lines'])} text blocks"
        parts.append(f"{len(d['added'])} text block(s) added, {len(d['removed'])} removed ({d['change_pct']}% of the page)")
    if not types:
        return None
    primary = next(t for t in TYPE_ORDER if t in types)
    return {"change_type": primary, "types": types, "summary": ". ".join(parts)[:500], "added": T.excerpt(d["added"]) if d else "",
            "removed": T.excerpt(d["removed"]) if d else "", "old_value": " · ".join(old_v.values())[:300], "new_value": " · ".join(new_v.values())[:300],
            "change_pct": d["change_pct"] if d else 0.0, "changed_lines": d["changed_lines"] if d else 0}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    snap_ds = str(call.setting("snapshots_dataset", "") or "")
    change_ds = str(call.setting("changes_dataset", "") or "")
    selector = str(call.setting("watch_selector", "") or "").strip() or None
    ignore = [str(p) for p in call.setting("ignore_patterns", []) or [] if str(p).strip()]
    min_lines = max(1, int(call.setting("min_changed_lines", 1)))
    cache: dict[str, str] = call.scratch.get("html") or {}
    pages = [it for it in items if it.url and not it.data.get("passthrough")]
    if not pages:
        call.notes.append("No pages to watch: add pages to the settings or pick a source dataset")
        return []
    existing: dict[str, dict[str, Any]] = {}
    if snap_ds:
        try:
            rows = await call.tool("dataset.query", summary=lambda r: {"rows": len(r)}, dataset_id=snap_ds, limit=5000)
        except (ValueError, RetryableError) as exc:
            rows = []
            await call.log(f"Snapshots could not be read, every page is a baseline: {exc}", "warn")
        existing = {str(r.get("url") or r.get("key")): r for r in rows}
    else:
        call.notes.append("No snapshots dataset configured: nothing can be compared, every run is a baseline")

    now = utcnow().isoformat(timespec="seconds")
    snapshots: list[tuple[dict[str, Any], str]] = []
    changes: list[tuple[dict[str, Any], str]] = []
    counts: Counter[str] = Counter()
    out: list[FlowItem] = []
    for it in pages:
        url = it.url or ""
        old_row = existing.get(url)
        status = it.data.get("http_status")
        it.data.update(url=url, changed=False, baseline=False, change=None)
        if it.data.get("fetched") is False:
            if status in REMOVED and old_row and old_row.get("status") not in REMOVED:
                change = {"change_type": "removed", "types": ["removed"], "summary": f"The page now returns HTTP {status}", "added": "", "removed": "",
                          "old_value": f"HTTP {old_row.get('status')}", "new_value": f"HTTP {status}", "change_pct": 100.0, "changed_lines": 0}
                counts["removed"] += 1
                _record(it, change, old_row.get("title") or url, now, changes, snapshots, {"url": url, "status": status, "last_checked": now, "last_changed": now})
                out.append(it)
            else:
                counts["unreachable"] += 1
                await call.log(f"Not checked, could not be read: {url} ({it.data.get('fetch_error') or status})", "warn")
            continue
        html = cache.get(url) or cache.get(it.data.get("final_url") or "")
        if html is None:
            continue
        try:
            lines = T.visible_lines(html, selector=selector, ignore=ignore)
        except ValueError as exc:
            call.notes.append(str(exc))
            counts["unreachable"] += 1
            continue
        if selector and not lines:
            call.notes.append(f"The watch selector '{selector}' matched nothing on {url}; the page was not compared")
            counts["unreachable"] += 1
            continue
        title = (T.parse_title(html) or it.title or url)[:200]
        new = {"title": title, "headings": T.headings(html), "prices": T.prices(lines, html), "lines": lines}
        fp = T.fingerprint(lines)
        row = {"url": url, "title": title, "status": status or 200, "fingerprint": fp, "word_count": sum(len(x.split()) for x in lines),
               "headings": _join(new["headings"][:15]), "prices": _join(new["prices"]), "snapshot": T.pack_lines(lines), "last_checked": now}
        if old_row is None:
            counts["baseline"] += 1
            it.data["baseline"] = True
            snapshots.append(({**row, "first_seen": now, "last_changed": "", "change_count": 0}, url))
            out.append(it)
            continue
        if old_row.get("fingerprint") == fp and old_row.get("status") not in REMOVED:
            counts["unchanged"] += 1
            snapshots.append(({"url": url, "last_checked": now, "status": row["status"]}, url))
            out.append(it)
            continue
        old_lines = T.unpack_lines(old_row.get("snapshot"))
        old = {"title": old_row.get("title") or "", "headings": _split(old_row.get("headings")), "prices": _split(old_row.get("prices")),
               "lines": old_lines or []}
        d = T.diff_lines(old_lines, lines) if old_lines is not None else None
        if d and d["changed_lines"] < min_lines:
            d = {**d, "changed_lines": 0}
        change = describe(old, new, d) if old_lines is not None else {
            "change_type": "content", "types": ["content"], "summary": "The page content changed (no stored text to compare with)", "added": "",
            "removed": "", "old_value": "", "new_value": "", "change_pct": 0.0, "changed_lines": 0}
        if change is None:
            counts["noise"] += 1  # below the threshold: refresh the snapshot, report nothing
            snapshots.append((row, url))
            out.append(it)
            continue
        counts["changed"] += 1
        _record(it, change, title, now, changes, snapshots, {**row, "last_changed": now, "change_count": int(old_row.get("change_count") or 0) + 1})
        out.append(it)

    if snap_ds and snapshots:
        await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=snap_ds, records=snapshots)
    if change_ds and changes:
        await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=change_ds, records=changes)
    elif changes:
        call.notes.append("No changes dataset configured: the changes are on this run only")

    changed = [i for i in out if i.data.get("changed")]
    report = [f"# {call.primary.name}", "", f"- Pages watched: **{len(pages)}**", f"- Changed: **{counts['changed'] + counts['removed']}**"
              f" · unchanged: **{counts['unchanged']}** · first look (baseline): **{counts['baseline']}**"]
    if counts["noise"]:
        report.append(f"- Tiny differences below the threshold (not reported): **{counts['noise']}**")
    if counts["unreachable"]:
        report.append(f"- Not checked (unreachable or selector found nothing): **{counts['unreachable']}**")
    if counts["baseline"] and not changed:
        report.append("- The first run only records what each page looks like now; changes appear from the next run.")
    if changed:
        report += ["", "## What changed", ""]
        for i in changed[:50]:
            c = i.data["change"]
            report.append(f"- [{i.title[:80]}]({i.url}): {c['summary']}")
    call.output("report", "\n".join(report))
    call.shared["changes"] = {"watched": len(pages), "changed": len(changed), "baseline": counts["baseline"]}
    await call.log(f"Watched {len(pages)} page(s): {len(changed)} changed, {counts['unchanged']} unchanged, {counts['baseline']} baseline")
    return out


def _record(it: FlowItem, change: dict[str, Any], title: str, now: str, changes: list, snapshots: list, snap: dict[str, Any]) -> None:
    url = it.url or ""
    rec = {"key": f"{url}#{now}", "url": url, "title": title, **{k: v for k, v in change.items() if k != "types"}, "changed_at": now}
    changes.append((rec, url))
    snapshots.append((snap, url))
    it.data.update(changed=True, change={**rec, "types": change["types"]})
