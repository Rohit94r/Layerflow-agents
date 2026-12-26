"""code_patch_build: Next.js metadata patches for the pages behind the items, as a reviewed pull request.

With a GitHub connection (REST API connection to https://api.github.com), `repo` and a page path pattern, each
page file is read (`repo.read`), its `export const metadata` is rewritten from the SEO block (aentazo/seo/nextjs.py)
and all changes form one patch (max 10 files / 200 lines, allowlisted files only). The patch is ALWAYS built as a
dry run first (diff, hash, rollback diff stored on the items); applying it opens a pull request branch and happens
only after a human approves this exact diff. The one exception is the owner's opt-in `auto_open_low_risk_pr`: a patch
that only edits the existing metadata block of up to 3 page files (Patch.low_risk) is opened as a pull request straight
away. Nothing is ever merged by Aentazo. Without a repository
connection a ready-to-paste metadata snippet is stored instead and nothing is sent anywhere."""

from __future__ import annotations

from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.harness.repo_rules import MAX_FILES, FileChange, Patch, PatchRejected, check_path
from aentazo.seo.nextjs import metadata_block, page_path, patch_page_source
from aentazo.platform.connections import DeliveryError
from aentazo.platform.flow import FlowItem
from aentazo.services.fetcher import FetchError

PENDING_KEY = "code_patch_pending_hash"


def repo_settings(call: AgentCall) -> dict[str, Any] | None:
    conns = call.setting("repo_connection", [])
    conn = conns[0] if isinstance(conns, list) and conns else (conns if isinstance(conns, str) else None)
    repo = str(call.setting("repo", "") or "").strip()
    if not conn or not repo:
        return None
    return {"connection_id": conn, "repo": repo, "branch": str(call.setting("repo_branch", "main") or "main"),
            "pattern": str(call.setting("page_path_pattern", "app/blog/{slug}/page.tsx"))}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    targets = [it for it in items if isinstance(it.data.get("seo"), dict) and it.data["seo"].get("title_tag")]
    target_ids = {id(it) for it in targets}
    for it in items:
        if id(it) not in target_ids:
            it.data["patch"] = {"status": "skipped", "reason": "No SEO block on this item (run the metadata step first)", "files": []}
    repo = repo_settings(call)
    if repo is None:
        for it in targets:
            it.data["patch"] = {"status": "suggestion", "files": [], "snippet": metadata_block(it.data["seo"]),
                                "reason": "No repository connected: paste this metadata into the page, or connect GitHub to get a pull request"}
        if targets:
            call.notes.append(f"{len(targets)} metadata snippet(s) prepared; connect a GitHub repository to get pull requests")
        await call.log(f"Prepared {len(targets)} metadata snippet(s) (no repository connected)")
        return items

    patch = Patch(title=f"metadata for {len(targets)} page(s)")
    by_path: dict[str, FlowItem] = {}
    for it in targets:
        await call.check_cancel()
        seo = it.data["seo"]
        path = page_path(repo["pattern"], slug=str(seo.get("slug") or ""), canonical=seo.get("canonical_url"))
        try:
            check_path(path)
        except PatchRejected as exc:
            it.data["patch"] = {"status": "rejected", "files": [path], "reason": str(exc)}
            continue
        if len(patch.changes) >= MAX_FILES:
            it.data["patch"] = {"status": "deferred", "files": [path], "reason": f"Max {MAX_FILES} files per patch; this page goes in the next run"}
            continue
        try:
            current = await call.tool("repo.read", summary=lambda r: {"path": r.get("path"), "chars": len(r.get("content") or "")},
                                      connection_id=repo["connection_id"], repo=repo["repo"], path=path, branch=repo["branch"])
        except (DeliveryError, FetchError, ValueError) as exc:
            it.data["patch"] = {"status": "not_found", "files": [path], "reason": f"Could not read {path}: {str(exc)[:160]}",
                                "snippet": metadata_block(seo)}
            continue
        before = str(current.get("content") or "")
        after = patch_page_source(before, seo)
        if after is None:
            it.data["patch"] = {"status": "manual", "files": [path], "snippet": metadata_block(seo),
                                "reason": "The page computes metadata in generateMetadata(); a developer applies this snippet"}
            continue
        if after == before:
            it.data["patch"] = {"status": "up_to_date", "files": [path], "reason": "The page metadata already matches"}
            continue
        patch.changes.append(FileChange(path=path, before=before, after=after, sha=current.get("sha")))
        by_path[path] = it

    if not patch.changes:
        await call.log("No page needs a metadata change")
        return items
    problems = patch.validate()
    if problems:
        for it in by_path.values():
            it.data["patch"] = {"status": "rejected", "files": list(by_path), "reason": "; ".join(problems)[:500]}
        await call.log("Patch rejected by the repository rules: " + "; ".join(problems)[:300], "warn")
        return items

    dry = await call.tool("repo.patch", summary=lambda r: {"diff_hash": r.get("diff_hash"), "files": len(r.get("files") or [])},
                          patch=patch, connection_id=repo["connection_id"], repo=repo["repo"], branch=repo["branch"], dry_run=True)
    summary = {k: dry.get(k) for k in ("diff_hash", "diff_lines", "files", "diff", "rollback_diff")}
    for path, it in by_path.items():
        change = next(c for c in patch.changes if c.path == path)
        it.data["patch"] = {"status": "dry_run", "files": [path], "diff": change.diff()[:20000], "rollback_diff": change.reverse_diff()[:20000],
                            "diff_hash": summary["diff_hash"], "patch_files": summary["files"], "pr_url": None}
    call.shared["code_patch"] = {"diff_hash": summary["diff_hash"], "files": summary["files"], "diff_lines": summary["diff_lines"],
                                 "diff": str(summary["diff"] or "")[:20000]}
    approved_hash = call.shared.get(PENDING_KEY)
    if approved_hash and approved_hash != summary["diff_hash"] and call.approved:
        call.notes.append("A page changed after the diff was approved: not applied. Run again to review the new diff.")
        await call.log("The diff changed since it was approved; nothing applied", "warn")
        return items
    call.shared[PENDING_KEY] = summary["diff_hash"]
    n = len(patch.changes)
    not_low = patch.low_risk() if call.setting("auto_open_low_risk_pr", False) else "the owner has not switched on low-risk pull requests"
    if not_low is None:
        if not call.persist:
            call.notes.append(f"Test run: would open a low-risk pull request with {n} file change(s) (diff {summary['diff_hash']}); nothing was sent")
            return items
        await call.log(f"Low-risk metadata-only patch ({n} file(s), {summary['diff_lines']} lines): opening the pull request without waiting, as set by the owner")
    else:
        if call.setting("auto_open_low_risk_pr", False):
            call.notes.append(f"This patch waits for approval because {not_low}")
        if not await call.gate("code_patch", pending=n, what=f"open a pull request with {n} file change(s) (diff {summary['diff_hash']})"):
            return items
    applied = await call.tool("repo.patch", summary=lambda r: {"pr_url": r.get("pr_url")}, patch=patch,
                              connection_id=repo["connection_id"], repo=repo["repo"], branch=repo["branch"], dry_run=False)
    for it in by_path.values():
        it.data["patch"].update(status="applied", pr_url=applied.get("pr_url"), branch=applied.get("branch"))
    call.shared["code_patch"]["pr_url"] = applied.get("pr_url")
    call.notes.append(f"Pull request opened: {applied.get('pr_url')}")
    await call.log(f"Pull request opened for {n} file(s): {applied.get('pr_url')}")
    return items
