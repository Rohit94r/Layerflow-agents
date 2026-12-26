"""Skill library and skill import.

Library: the built-in playbooks shipped in config/skills/<room>/*.md (the same files a room gets when it is activated). A
workspace can list them with their install state and install one, several, or every playbook of a room ("Upskill this room").

Import: SKILL.md-style skills from a public Git repository or a raw markdown URL, e.g.
  https://github.com/owner/repo                       every SKILL.md in the repository
  https://github.com/owner/repo/tree/main/skills/seo  every SKILL.md under that folder
  https://github.com/owner/repo/blob/main/x/SKILL.md  one file
  https://raw.githubusercontent.com/owner/repo/main/x/SKILL.md, or any https URL of a .md file
Front matter `name` / `description` (and optional `title`) are read; the body is the procedure. A body longer than the skill
limit is shortened at a paragraph boundary and says so. Bodies go through the same safety checks as every skill (prompt
injection, credentials): a skill that fails them is skipped with the reason. Nothing is executed: only markdown is read.
All requests go through the polite fetcher (SSRF guard, size cap)."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.brain import skills as sk
from aentazo.brain.memory import BrainError
from aentazo.core.config import get_settings

MAX_IMPORT = 25
SKIP_NAMES = {"readme", "license", "changelog", "contributing", "code_of_conduct", "security"}


# ---------------------------------------------------------------- library
def _parse(text: str, fallback_name: str) -> dict[str, Any]:
    """Front matter (`key: value`, `key: [a, b]`) and the body of a markdown skill."""
    meta: dict[str, Any] = {}
    body = text
    m = re.match(r"^\ufeff?---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if m:
        body = m.group(2)
        for line in m.group(1).splitlines():
            if ":" not in line or line.startswith((" ", "\t", "-")):
                continue
            k, _, v = line.partition(":")
            v = v.strip().strip('"').strip("'")
            meta[k.strip().lower()] = [x.strip().strip('"\'') for x in v.strip("[]").split(",") if x.strip()] if v.startswith("[") else v
    body = body.strip()
    title = str(meta.get("title") or "")
    if not title:
        h = re.search(r"^#\s+(.+)$", body, re.M)
        title = h.group(1).strip() if h else ""
    return {"name": str(meta.get("name") or fallback_name), "title": title, "description": str(meta.get("description") or ""),
            "agents": meta.get("agents") if isinstance(meta.get("agents"), list) else [], "body": body}


def library() -> list[dict[str, Any]]:
    """Every built-in playbook: {name, title, description, agents, room, body}."""
    root = get_settings().config_dir / "skills"
    out = []
    if not root.is_dir():
        return out
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        for path in sorted(folder.glob("*.md")):
            pb = _parse(path.read_text(encoding="utf-8"), path.stem)
            pb["name"] = path.stem  # the file name is the playbook's identity (as when a room is activated)
            pb["room"] = folder.name
            out.append(pb)
    return out


async def library_state(db: AsyncSession, tenant_id: uuid.UUID, room: str | None = None) -> list[dict[str, Any]]:
    installed = {r.name: r for r in await sk.list_skills(db, tenant_id)}
    items = []
    for pb in library():
        if room and pb["room"] != room:
            continue
        row = installed.get(pb["name"])
        items.append({"name": pb["name"], "title": pb["title"], "description": pb["description"], "agents": pb["agents"], "room": pb["room"],
                      "installed": row is not None and row.status != "archived", "status": row.status if row is not None else None})
    return items


async def install_library(db: AsyncSession, tenant_id: uuid.UUID, names: list[str], user_id: uuid.UUID | None) -> dict[str, list]:
    """Install the named playbooks (an archived one is brought back). Returns {installed, skipped: [{name, reason}]}."""
    by_name = {pb["name"]: pb for pb in library()}
    installed, skipped = [], []
    for name in dict.fromkeys(names):
        pb = by_name.get(name)
        if pb is None:
            skipped.append({"name": name, "reason": "Not in the skill library"})
            continue
        try:
            await sk.create(db, tenant_id, name=pb["name"], title=pb["title"], body=pb["body"], description=pb["description"],
                            agents=pb["agents"], source="library", created_by=user_id)
            installed.append(name)
        except BrainError as exc:
            if exc.code != "skill_exists":
                skipped.append({"name": name, "reason": exc.message})
                continue
            row = await sk.get(db, tenant_id, name)
            if row.status == "archived":
                row.status = "active"  # brought back first: an archived skill cannot be patched
                await sk.patch(db, tenant_id, name, body=pb["body"], title=pb["title"], description=pb["description"], agents=pb["agents"],
                               note="Re-installed from the skill library", created_by=user_id)
                row.status = "active"
                installed.append(name)
            else:
                skipped.append({"name": name, "reason": "Already installed"})
    return {"installed": installed, "skipped": skipped}


# ---------------------------------------------------------------- import from a repository
class ImportError_(BrainError):
    pass


def _shorten(body: str) -> tuple[str, bool]:
    limit = sk.MAX_BODY - 120  # room for the note below
    if len(body) <= sk.MAX_BODY:
        return body, False
    cut = body[:limit]
    at = cut.rfind("\n\n")
    cut = cut[: at if at > limit // 2 else limit].rstrip()
    return cut + "\n\n(Shortened on import: the full text is in the source repository.)", True


def _github_parts(url: str) -> dict[str, str] | None:
    """github.com/owner/repo[/tree|blob/branch/path] → parts. None for other hosts."""
    p = urlsplit(url)
    if p.hostname not in ("github.com", "www.github.com"):
        return None
    seg = [s for s in p.path.split("/") if s]
    if len(seg) < 2:
        raise ImportError_("bad_url", "A GitHub link needs the owner and the repository, like https://github.com/owner/repo")
    out = {"owner": seg[0], "repo": seg[1].removesuffix(".git"), "kind": "repo", "ref": "", "path": ""}
    if len(seg) >= 4 and seg[2] in ("tree", "blob"):
        out.update(kind=seg[2], ref=seg[3], path="/".join(seg[4:]))
    return out


async def _get(fetcher, url: str, *, accept: str = "*/*") -> tuple[int, str]:
    from aentazo.services.fetcher import FetchError

    try:
        resp = await fetcher.send("GET", url, headers={"Accept": accept, "User-Agent": "Aentazo-skill-import"}, timeout_s=20)
    except FetchError as exc:
        raise ImportError_("fetch_failed", f"Could not read {url}: {exc}") from exc
    return resp.status_code, resp.text


async def _discover(fetcher, url: str) -> list[tuple[str, str]]:
    """[(raw_url, fallback_name)] of the markdown skills behind `url`."""
    import json

    gh = _github_parts(url)
    if gh is None:
        if not urlsplit(url).path.lower().endswith(".md"):
            raise ImportError_("bad_url", "Paste a GitHub repository or folder link, or a direct link to a .md file")
        return [(url, Path(urlsplit(url).path).parent.name if Path(urlsplit(url).path).stem.lower() == "skill" else Path(urlsplit(url).path).stem)]
    owner, repo = quote(gh["owner"]), quote(gh["repo"])
    if gh["kind"] == "blob":
        raw = f"https://raw.githubusercontent.com/{owner}/{repo}/{quote(gh['ref'])}/{quote(gh['path'])}"
        p = Path(gh["path"])
        return [(raw, p.parent.name if p.stem.lower() == "skill" else p.stem)]
    ref = gh["ref"]
    if not ref:
        code, text = await _get(fetcher, f"https://api.github.com/repos/{owner}/{repo}", accept="application/vnd.github+json")
        if code == 404:
            raise ImportError_("not_found", "That repository was not found (it must be public)")
        if code >= 400:
            raise ImportError_("fetch_failed", f"GitHub answered {code} for the repository")
        ref = str(json.loads(text).get("default_branch") or "main")
    code, text = await _get(fetcher, f"https://api.github.com/repos/{owner}/{repo}/git/trees/{quote(ref)}?recursive=1",
                            accept="application/vnd.github+json")
    if code == 404:
        raise ImportError_("not_found", f"Branch or folder not found: {ref}")
    if code >= 400:
        raise ImportError_("fetch_failed", f"GitHub answered {code} for the file list")
    prefix = gh["path"].strip("/")
    paths = [t["path"] for t in json.loads(text).get("tree") or [] if t.get("type") == "blob" and str(t.get("path", "")).lower().endswith(".md")]
    if prefix:
        paths = [p for p in paths if p == prefix or p.startswith(prefix + "/")]
    skills = [p for p in paths if Path(p).name.lower() == "skill.md"]
    if not skills:  # a folder of plain playbooks (like config/skills/seo): every .md except the usual repository files
        skills = [p for p in paths if Path(p).stem.lower() not in SKIP_NAMES]
    base = f"https://raw.githubusercontent.com/{owner}/{repo}/{quote(ref)}/"
    return [(base + quote(p), Path(p).parent.name if Path(p).stem.lower() == "skill" else Path(p).stem) for p in skills[:MAX_IMPORT]]


async def import_skills(db: AsyncSession, tenant_id: uuid.UUID, url: str, *, agents: list[str], replace: bool,
                        user_id: uuid.UUID | None, fetcher) -> dict[str, Any]:
    """Import every skill found at `url`, attached to `agents` (empty = every agent unless the file names its agents).
    Returns {found, imported: [{name, title, shortened}], updated, skipped: [{name, reason}]}."""
    url = url.strip()
    if not url.startswith("https://"):
        raise ImportError_("bad_url", "Use an https:// link")
    files = await _discover(fetcher, url)
    if not files:
        raise ImportError_("no_skills", "No SKILL.md or markdown files were found at that link")
    imported, updated, skipped = [], [], []
    for raw, fallback in files:
        code, text = await _get(fetcher, raw)
        if code >= 400:
            skipped.append({"name": fallback, "reason": f"Could not read the file ({code})"})
            continue
        sk_ = _parse(text, fallback)
        body, short = _shorten(sk_["body"])
        try:
            name = sk._clean_name(sk_["name"])
        except BrainError:
            name = re.sub(r"[^a-z0-9-]+", "-", fallback.lower()).strip("-")[:48] or "imported-skill"
        attach = agents or [a for a in sk_["agents"] if isinstance(a, str)]
        try:
            sk._check_agents(attach)
        except BrainError:
            attach = agents  # the file names agents this product does not have: attach to what the user chose
        try:
            await sk.create(db, tenant_id, name=name, title=sk_["title"] or name.replace("-", " ").capitalize(), body=body,
                            description=sk_["description"][:sk.MAX_DESCRIPTION], agents=attach, source="import", created_by=user_id)
            imported.append({"name": name, "title": sk_["title"] or name, "shortened": short})
        except BrainError as exc:
            if exc.code == "skill_exists" and replace:
                await sk.patch(db, tenant_id, name, body=body, title=sk_["title"] or None, description=sk_["description"][:sk.MAX_DESCRIPTION],
                               agents=attach, note=f"Re-imported from {url}"[:300], created_by=user_id)
                updated.append(name)
            else:
                skipped.append({"name": name, "reason": "A skill with this name already exists" if exc.code == "skill_exists" else exc.message})
    return {"found": len(files), "imported": imported, "updated": updated, "skipped": skipped}
