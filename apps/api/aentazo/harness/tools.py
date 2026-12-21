"""Harness tools added to the platform tool registry (`aentazo.platform.tools`). They go through the same `invoke()`:
permission check against the agent's allowlist, timeout, retries, redacted `tool.called` / `tool.result` events and
an audit row for side effects. Test runs (persist=False) never write or call out for side-effect tools.

    image.upload      store a licensed image in the workspace media folder, return its public path
    repo.read         read an allowlisted source file from a GitHub repository (REST API connection)
    repo.patch        dry-run (default) or apply an approved patch as a pull request branch
    dataset.query     filter / sort dataset records for page data (read-only)
    indexnow.submit   notify IndexNow search engines about new or updated URLs
    gsc.import        parse a Google Search Console CSV export (performance report) into rows
    image.probe       size, type and HTTP status of an image without downloading it (HEAD / 1-byte ranged GET)
    image.render      render the client's branded image template (brand colours, font, logo) into the media folder
    video.render      short vertical branded video (FFmpeg) from an article's title, headings and pictures

Lead Generation room tools (read-only: email.verify, places.search, brain.search; audited side effects, which the
sub-agents gate with the "outreach" effect: email.send, campaign.create, proposal.create):

    email.verify      syntax + free-webmail / role / disposable flags + DNS MX (no SMTP probing; see services/emailcheck.py)
    places.search     Google Maps businesses through a SerpApi, Google Places or Apify connection, one normalised shape
    email.send        one e-mail through an email_smtp connection (Gmail = smtp.gmail.com + app password)
    campaign.create   Instantly API v2: campaign (paused unless activate) + leads
    proposal.create   PandaDoc API v1: document from a template, sent only when send=true and the document is ready
    brain.search      the calling workspace's brain memories matching a query
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import re
import uuid
from typing import Any
from urllib.parse import quote, urlsplit

from aentazo.platform.tools import TOOLS, ToolInfo, tool

S = {"type": "string"}
N = {"type": "number"}
B = {"type": "boolean"}
ARR = {"type": "array"}
OBJ = {"type": "object"}


def _obj(**props: Any) -> dict[str, Any]:
    return {"type": "object", "properties": props}


NEW_TOOLS = (
    ToolInfo("image.upload", "Upload an image", "Download a licensed image (size-capped) into the workspace media folder.", "media",
             ["media:write"], _obj(url=S, alt=S, credit=S, license=S), _obj(path=S, url=S, bytes=N, sha256=S), timeout_s=45, retries=1,
             side_effects=True),
    ToolInfo("image.probe", "Measure an image", "HTTP status, file size and type of an image from its headers (HEAD, or a 1-byte ranged GET) "
             "without downloading it. SSRF guard, robots.txt and per-domain rate limits apply.", "media", ["network:public"],
             _obj(url=S), _obj(status=N, bytes=N, content_type=S, final_url=S), timeout_s=30, retries=1),
    ToolInfo("repo.read", "Read a source file", "Read an allowlisted file (pages, layout, sitemap, robots, MDX) from a GitHub repository.",
             "code", ["repo:read"], _obj(connection_id=S, repo=S, path=S, branch=S), _obj(path=S, content=S, sha=S),
             requires_connection=["rest_api"], timeout_s=45, retries=1),
    ToolInfo("repo.patch", "Propose or apply a code patch", "Unified diff on allowlisted SEO files (max 10 files / 200 lines). Dry run "
             "by default; applying opens a pull request branch and needs approval.", "code", ["repo:write", "external:side_effect"],
             _obj(connection_id=S, repo=S, branch=S, dry_run=B), _obj(diff_hash=S, files=ARR, pr_url=S), requires_connection=["rest_api"],
             timeout_s=120, side_effects=True),
    ToolInfo("dataset.query", "Query dataset records", "Filter, sort and limit records of a workspace dataset (read-only).", "data",
             ["dataset:read"], _obj(dataset_id=S, filters=ARR, sort=S, limit=N), _obj(records=ARR), timeout_s=30),
    ToolInfo("indexnow.submit", "Notify search engines", "Submit new or updated URLs to IndexNow (Bing, Yandex, Seznam, Naver).",
             "seo", ["network:public", "external:side_effect"], _obj(urls=ARR, key=S), _obj(status=N, submitted=N), timeout_s=30,
             side_effects=True),
    ToolInfo("gsc.import", "Import Search Console data", "Parse a Google Search Console performance CSV export into rows.", "seo",
             ["data:write"], _obj(csv_text=S), _obj(rows=ARR), timeout_s=30),
    ToolInfo("gsc.query", "Read Search Console", "Real queries and pages from the connected Google Search Console property (read-only, last 28 days).",
             "seo", ["network:public"], _obj(dimensions=ARR, days=N, rows=N), _obj(rows=ARR), requires_connection=["google_search_console"],
             timeout_s=60, retries=1),
    ToolInfo("backlinks.fetch", "Read backlink data", "Referring domains or backlinks of any domain from the workspace's DataForSEO "
             "connection (read-only; DataForSEO bills the client's own account per request).", "seo", ["network:public"],
             _obj(target=S, kind=S, limit=N, status=S), _obj(connected=B, items=ARR, total=N, cost=N), requires_connection=["dataforseo"],
             timeout_s=120, retries=1),
    ToolInfo("content.list", "List workspace content", "Titles, slugs, status, SEO and text of the workspace's content (read-only), "
             "for de-duplication, internal links and reports.", "data", ["content:read"], _obj(status=S, limit=N, q=S),
             _obj(items=ARR), timeout_s=30),
    ToolInfo("content.hold", "Record why content was held", "Saves the auto-publish hold (quality score, threshold, failed checks, "
             "what to fix) on a content item of this workspace so the dashboard shows the exact reason. Never publishes anything.",
             "data", ["data:write"], _obj(content_id=S, hold=OBJ), _obj(saved=B), timeout_s=30),
    ToolInfo("workspace.profile", "Save the business profile", "Read, or save, what the business is (type, summary, audience, "
             "offerings, subjects, which SEO features fit). Every agent's prompt includes it.", "data", ["data:write"], _obj(profile=OBJ),
             _obj(profile=OBJ, saved=B), timeout_s=30),
    ToolInfo("image.render", "Render a branded image", "Render the client's branded picture template (brand colours, heading font, "
             "logo, title) as a 1200x630 PNG in the workspace media folder. Used when no real photo fits a slot.", "media",
             ["media:write"], _obj(title=S, eyebrow=S, brand_kit=OBJ, domain=S), _obj(path=S, url=S, bytes=N, sha256=S, font=S),
             timeout_s=60, retries=0, side_effects=True),
    ToolInfo("video.render", "Make a short branded video", "A vertical 1080x1920 MP4 (no audio) from the article's title, section "
             "headings and pictures on the client's brand template, encoded locally with FFmpeg and saved as a workspace asset.",
             "media", ["media:write"], _obj(title=S, points=ARR, image_urls=ARR, brand_kit=OBJ, domain=S, content_id=S, seconds_per_frame=N),
             _obj(asset_id=S, url=S, bytes=N, seconds=N, frames=N), timeout_s=240, retries=0, side_effects=True),
    ToolInfo("email.verify", "Verify an e-mail address", "Syntax, free-webmail / role / disposable flags and a DNS MX lookup. "
             "Never probes the mailbox over SMTP.", "leads", ["network:public"], _obj(email=S),
             _obj(email=S, syntax_ok=B, domain=S, has_mx=B, mx=ARR, free_webmail=B, role_account=B, disposable=B, status=S), timeout_s=15),
    ToolInfo("places.search", "Search Google Maps businesses", "Local businesses from SerpApi (Google Maps engine), Google Places or "
             "Apify, normalised to name, address, phone, website, maps_url, rating, reviews, category, place_id.", "leads",
             ["network:allowlisted"], _obj(connection_id=S, query=S, region=S, limit=N), _obj(results=ARR, provider=S),
             requires_connection=["serpapi", "google_places", "apify"], timeout_s=180, retries=1),
    ToolInfo("osm.places", "Search OpenStreetMap businesses (free)", "Local businesses with a published phone, e-mail or website from "
             "OpenStreetMap through the public Overpass API. No key needed; the same shape as places.search.", "leads",
             ["network:public"], _obj(query=S, region=S, limit=N), _obj(results=ARR, provider=S), timeout_s=90, retries=1),
    ToolInfo("email.send", "Send one e-mail", "One message through an SMTP connection (Gmail works with smtp.gmail.com and an app password).",
             "leads", ["external:side_effect"], _obj(connection_id=S, to=S, subject=S, text=S, reply_to=S), _obj(ok=B, message_id=S),
             requires_connection=["email_smtp"], timeout_s=60, side_effects=True),
    ToolInfo("campaign.create", "Create a cold e-mail campaign", "Instantly API v2: a campaign with the e-mail variants and its leads; "
             "created paused, activated only when activate is true.", "leads", ["external:side_effect", "network:allowlisted"],
             _obj(connection_id=S, name=S, variants=ARR, leads=ARR, activate=B), _obj(campaign_id=S, leads_added=N, status=S),
             requires_connection=["instantly"], timeout_s=180, side_effects=True),
    ToolInfo("proposal.create", "Create a proposal", "PandaDoc API v1: a document from a template for one recipient; sent only when "
             "send is true and the document is ready.", "leads", ["external:side_effect", "network:allowlisted"],
             _obj(connection_id=S, name=S, template_id=S, recipient=OBJ, tokens=OBJ, send=B), _obj(document_id=S, status=S, url=S),
             requires_connection=["pandadoc"], timeout_s=120, side_effects=True),
    ToolInfo("brain.search", "Search workspace memory", "Active brain memories of this workspace that match a query (read-only).",
             "data", ["brain:read"], _obj(query=S, limit=N, scope=S), _obj(results=ARR), timeout_s=30),
    ToolInfo("runs.pending", "List runs waiting for approval", "Runs paused for a human decision, with the paused step, its sub-steps "
             "and the run's draft content (read-only).", "data", ["runs:read"], _obj(limit=N), _obj(items=ARR), timeout_s=30),
)
for _t in NEW_TOOLS:
    TOOLS.setdefault(_t.key, _t)


# ---------------------------------------------------------------- image.upload
IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
IMAGE_MAX_BYTES = 3 * 1024 * 1024


@tool("image.upload")
async def image_upload(rctx, url: str, alt: str | None = None, credit: str | None = None, license: str | None = None) -> dict[str, Any]:
    """Copies the image into <SITE_ROOT>/<workspace>/media/ (served at /site/<workspace>/media/<file>) so the published
    page never hot-links a third-party server. The licence and credit travel with the record."""
    from aentazo.core.config import get_settings

    if not rctx.persist:
        return {"dry_run": True, "url": url, "path": None, "bytes": 0, "sha256": None}
    res = await rctx.fetcher.get(url, respect_robots=False, use_cache=False, accept=tuple(IMAGE_TYPES), max_bytes=IMAGE_MAX_BYTES)
    data = res.content
    ctype = (res.content_type or "").split(";")[0].strip().lower()
    ext = IMAGE_TYPES.get(ctype) or _sniff(data)
    if ext is None:
        raise ValueError(f"{url} is not a JPEG/PNG/WebP/GIF image")
    digest = hashlib.sha256(data).hexdigest()
    s = get_settings()
    folder = s.site_root / rctx.tenant.slug / "media"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{digest[:24]}.{ext}"
    path = folder / name
    if not path.exists():
        path.write_bytes(data)
    public = f"{s.app_base_url.rstrip('/')}/site/{rctx.tenant.slug}/media/{name}"
    return {"path": path.as_posix(), "url": public, "bytes": len(data), "sha256": digest, "alt": alt, "credit": credit, "license": license,
            "source_url": url}


@tool("image.probe")
async def image_probe(rctx, url: str) -> dict[str, Any]:
    """Headers only: the image bytes are never downloaded. A refused robots.txt is reported (blocked_by_robots), not bypassed."""
    return await rctx.fetcher.probe(url, respect_robots=True)  # type: ignore[return-value]


def _sniff(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8"):
        return "jpg"
    if data.startswith(b"\x89PNG"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


# ---------------------------------------------------------------- image.render
FONT_MAX_BYTES = 2 * 1024 * 1024
LOGO_MAX_BYTES = 1024 * 1024
OLD_BROWSER_UA = "Mozilla/5.0 (Windows NT 6.1) AppleWebKit/534.30 (KHTML, like Gecko) Safari/534.30"  # Google Fonts then serves TTF


async def _brand_font(rctx, family: str | None) -> tuple[bytes | None, str]:
    """The brand's heading font as TrueType bytes (Google Fonts, cached on disk); None when it cannot be loaded."""
    from aentazo.core.config import get_settings
    from aentazo.seo.brandimage import font_file_url, google_font_css_url
    from aentazo.services.fetcher import FetchError

    if not family:
        return None, "system font (no brand font found)"
    folder = get_settings().site_root / "_fonts"
    safe = re.sub(r"[^a-z0-9]+", "-", family.lower()).strip("-")
    cached = folder / f"{safe}-700.ttf"
    if cached.is_file() and cached.stat().st_size > 0:
        return cached.read_bytes(), family
    try:
        css = await rctx.fetcher.get(google_font_css_url(family), respect_robots=False, use_cache=True, accept=("text/css",),
                                     headers={"User-Agent": OLD_BROWSER_UA})
        file_url = font_file_url(css.text or "")
        if not file_url:
            return None, f"system font ({family} is not a Google Font)"
        res = await rctx.fetcher.get(file_url, respect_robots=False, use_cache=False, accept=("font/ttf", "font/otf", "application/octet-stream",
                                     "font/sfnt", "application/x-font-ttf"), max_bytes=FONT_MAX_BYTES)
    except (FetchError, ValueError):
        return None, f"system font ({family} could not be downloaded)"
    data = res.content
    if data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        return None, f"system font ({family} file is not TrueType)"
    folder.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(data)
    return data, family


@tool("image.render")
async def image_render(rctx, title: str, eyebrow: str = "", brand_kit: dict[str, Any] | None = None, domain: str = "") -> dict[str, Any]:
    """The branded template from seo/brandimage.py with the brand kit read from the client's site (colours, fonts,
    logo). Saved in <SITE_ROOT>/<workspace>/media/ like an uploaded image. A test run renders but stores nothing."""
    from aentazo.core.config import get_settings
    from aentazo.seo.brandimage import render
    from aentazo.services.fetcher import FetchError

    kit = brand_kit or {}
    colors = kit.get("colors") or {}
    fonts = kit.get("fonts") or {}
    heading, font_used = await _brand_font(rctx, fonts.get("heading") or fonts.get("body"))
    logo_bytes = None
    logo_url = (kit.get("logo") or {}).get("url")
    if logo_url and not str(logo_url).lower().endswith(".svg"):
        try:
            res = await rctx.fetcher.get(str(logo_url), respect_robots=False, use_cache=True, accept=tuple(IMAGE_TYPES), max_bytes=LOGO_MAX_BYTES)
            logo_bytes = res.content
        except (FetchError, ValueError):
            logo_bytes = None
    data = render(title=title, eyebrow=eyebrow, brand=str(kit.get("name") or ""), domain=domain, primary=colors.get("primary"),
                  secondary=colors.get("secondary"), heading_font=heading, body_font=heading, logo=logo_bytes)
    digest = hashlib.sha256(data).hexdigest()
    meta = {"bytes": len(data), "sha256": digest, "font": font_used, "primary": colors.get("primary"), "logo": bool(logo_bytes),
            "width": 1200, "height": 630}
    if not rctx.persist:
        return {"dry_run": True, "path": None, "url": None, **meta}
    s = get_settings()
    folder = s.site_root / rctx.tenant.slug / "media"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"brand-{digest[:24]}.png"
    path = folder / name
    if not path.exists():
        path.write_bytes(data)
    url = f"{s.app_base_url.rstrip('/')}/site/{rctx.tenant.slug}/media/{name}"
    from aentazo.platform.assets import record_generated

    asset = await record_generated(rctx.tenant.id, kind="generated_image", filename=name, content_type="image/png", data=data,
                                   meta={"run_id": str(rctx.run_id) if rctx.run_id else None, "title": title[:200], "media_url": url,
                                         "sha256": digest}, width=1200, height=630)
    return {"path": path.as_posix(), "url": url, "asset_id": str(asset.id), **meta}


# ---------------------------------------------------------------- video.render
VIDEO_PICTURE_MAX_BYTES = 3 * 1024 * 1024


async def _picture_bytes(rctx, url: str) -> bytes | None:
    """An article picture for the video: a stored copy from the workspace media folder, else downloaded (size-capped)."""
    from aentazo.core.config import get_settings
    from aentazo.services.fetcher import FetchError

    s = get_settings()
    prefix = f"{s.app_base_url.rstrip('/')}/site/{rctx.tenant.slug}/media/"
    if url.startswith(prefix):
        local = s.site_root / rctx.tenant.slug / "media" / url[len(prefix):].split("?")[0]
        if local.is_file() and "/" not in url[len(prefix):]:
            return local.read_bytes()
    try:
        res = await rctx.fetcher.get(url, respect_robots=False, use_cache=True, accept=tuple(IMAGE_TYPES), max_bytes=VIDEO_PICTURE_MAX_BYTES)
    except (FetchError, ValueError):
        return None
    return res.content if _sniff(res.content) or (res.content_type or "").split(";")[0].strip().lower() in IMAGE_TYPES else None


@tool("video.render")
async def video_render(rctx, title: str, points: list[str] | None = None, image_urls: list[str] | None = None,
                       brand_kit: dict[str, Any] | None = None, domain: str = "", content_id: str | None = None,
                       seconds_per_frame: float = 2.5) -> dict[str, Any]:
    """Frames from the brand template + the article's own pictures, encoded with FFmpeg. Saved as a `generated_video`
    workspace asset linked to the run and the article. A test run builds the frames but encodes and stores nothing."""
    from aentazo.core.config import get_settings
    from aentazo.platform.assets import public_url, record_generated
    from aentazo.seo import video
    from aentazo.services.fetcher import FetchError

    kit = brand_kit or {}
    heading, _font_used = await _brand_font(rctx, (kit.get("fonts") or {}).get("heading") or (kit.get("fonts") or {}).get("body"))
    logo_bytes = None
    logo_url = (kit.get("logo") or {}).get("url")
    if logo_url and not str(logo_url).lower().endswith(".svg"):
        try:
            res = await rctx.fetcher.get(str(logo_url), respect_robots=False, use_cache=True, accept=tuple(IMAGE_TYPES), max_bytes=LOGO_MAX_BYTES)
            logo_bytes = res.content
        except (FetchError, ValueError):
            logo_bytes = None
    pictures = [b for b in [await _picture_bytes(rctx, str(u)) for u in (image_urls or [])[: video.MAX_PICTURES]] if b]
    pngs = video.frames(title=title, points=[str(p) for p in points or []], pictures=pictures, brand_kit=kit, domain=domain,
                        heading_font=heading, logo=logo_bytes)
    seconds = round(len(pngs) * float(seconds_per_frame), 1)
    if not rctx.persist:
        return {"dry_run": True, "asset_id": None, "url": None, "bytes": 0, "seconds": seconds, "frames": len(pngs), "pictures": len(pictures)}
    data = await video.encode(pngs, seconds_per_frame=float(seconds_per_frame))
    digest = hashlib.sha256(data).hexdigest()
    asset = await record_generated(rctx.tenant.id, kind="generated_video", filename=f"video-{digest[:24]}.mp4", content_type="video/mp4",
                                   data=data, meta={"run_id": str(rctx.run_id) if rctx.run_id else None, "content_id": content_id,
                                                    "title": title[:200], "seconds": seconds, "frames": len(pngs), "pictures": len(pictures),
                                                    "sha256": digest}, width=video.WIDTH, height=video.HEIGHT)
    return {"asset_id": str(asset.id), "url": public_url(asset.id, get_settings().app_base_url), "bytes": len(data), "seconds": seconds,
            "frames": len(pngs), "pictures": len(pictures)}


# ---------------------------------------------------------------- repo.read / repo.patch (GitHub over a REST API connection)
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


async def _repo_conn(rctx, connection_id: str):
    from aentazo.platform.tools.impl import _connections

    conns = await _connections(rctx, [connection_id])
    if not conns:
        raise ValueError("The repository connection no longer exists")
    conn = conns[0]
    host = urlsplit((conn.config or {}).get("base_url") or "").hostname or ""
    if conn.kind != "rest_api" or not host.endswith("github.com"):
        raise ValueError("Code patches need a REST API connection to https://api.github.com with a fine-grained token")
    return conn


@tool("repo.read")
async def repo_read(rctx, connection_id: str, repo: str, path: str, branch: str = "main") -> dict[str, Any]:
    from aentazo.harness.repo_rules import check_path
    from aentazo.platform.connections import rest_request

    if not REPO_RE.match(repo or ""):
        raise ValueError("repo must look like owner/name")
    check_path(path)
    conn = await _repo_conn(rctx, connection_id)
    res = await rest_request(conn, "GET", f"/repos/{repo}/contents/{quote(path)}?ref={quote(branch)}", None, rctx.fetcher)
    body = res.get("body") or {}
    content = base64.b64decode(body.get("content") or "").decode("utf-8", errors="replace") if isinstance(body, dict) else ""
    return {"path": path, "content": content, "sha": body.get("sha") if isinstance(body, dict) else None}


@tool("repo.patch")
async def repo_patch(rctx, patch: Any, connection_id: str | None = None, repo: str | None = None, branch: str = "main",
                     dry_run: bool = True) -> dict[str, Any]:
    """`patch` is an aentazo.harness.repo_rules.Patch. Dry run returns the diff + hash + rollback diff. Apply (after
    approval) creates branch `aentazo/seo-<hash>`, commits each file through the contents API and opens a PR."""
    from aentazo.platform.connections import rest_request

    problems = patch.validate()
    if problems:
        raise ValueError("Patch rejected: " + "; ".join(problems))
    out = patch.summary()
    if dry_run or not rctx.persist:
        return {**out, "dry_run": True, "pr_url": None}
    if not connection_id or not repo or not REPO_RE.match(repo):
        raise ValueError("Applying a patch needs a GitHub connection and repo (owner/name)")
    conn = await _repo_conn(rctx, connection_id)
    ref = await rest_request(conn, "GET", f"/repos/{repo}/git/ref/heads/{quote(branch)}", None, rctx.fetcher)
    base_sha = ((ref.get("body") or {}).get("object") or {}).get("sha")
    if not base_sha:
        raise ValueError(f"Branch '{branch}' was not found in {repo}")
    new_branch = f"aentazo/seo-{out['diff_hash']}"
    await rest_request(conn, "POST", f"/repos/{repo}/git/refs", {"ref": f"refs/heads/{new_branch}", "sha": base_sha}, rctx.fetcher)
    for change in patch.changes:
        body: dict[str, Any] = {"message": f"SEO: {patch.title} ({change.path})", "branch": new_branch,
                                "content": base64.b64encode(change.after.encode("utf-8")).decode("ascii")}
        if change.sha:
            body["sha"] = change.sha
        await rest_request(conn, "PUT", f"/repos/{repo}/contents/{quote(change.path)}", body, rctx.fetcher)
    pr = await rest_request(conn, "POST", f"/repos/{repo}/pulls", {
        "title": f"SEO: {patch.title}", "head": new_branch, "base": branch,
        "body": "Proposed by the Aentazo SEO Applier and approved in the dashboard.\n\n"
                f"Diff hash `{out['diff_hash']}` · {out['diff_lines']} changed line(s) · files: {', '.join(out['files'])}\n\n"
                "Rollback: revert this PR (the rollback diff is stored in the run's delivery log).",
    }, rctx.fetcher)
    return {**out, "dry_run": False, "branch": new_branch, "pr_url": (pr.get("body") or {}).get("html_url")}


# ---------------------------------------------------------------- dataset.query
@tool("dataset.query")
async def dataset_query(rctx, dataset_id: str, filters: list[dict[str, Any]] | None = None, sort: str | None = None,
                        descending: bool = False, limit: int = 200) -> list[dict[str, Any]]:
    """Records as plain dicts ({key, source_url, **data}) after `data_transform`-style filters, so agents never
    touch the database session directly."""
    from datetime import date

    from aentazo.platform.flow import FlowItem
    from aentazo.platform.kinds.data_transform import passes
    from aentazo.platform.tools.impl import dataset_read

    rows = await dataset_read(rctx, dataset_id)
    out = []
    today = date.today()
    for r in rows:
        rec = {"key": r.key, "source_url": r.source_url, **(r.data or {})}
        probe = FlowItem(title=str(r.key), data=dict(r.data or {}))
        if all(passes(probe, f, today) for f in (filters or [])):
            out.append(rec)
    if sort:
        def sort_key(rec: dict[str, Any]) -> tuple[int, Any]:
            v = rec.get(sort)
            if v is None:
                return (1, 0)
            return (0, v if isinstance(v, int | float) else str(v).lower())

        out.sort(key=sort_key, reverse=descending)
    return out[: max(1, min(int(limit), 5000))]


# ---------------------------------------------------------------- indexnow.submit
@tool("indexnow.submit")
async def indexnow_submit(rctx, urls: list[str], key: str, key_location: str | None = None) -> dict[str, Any]:
    """POST https://api.indexnow.org/indexnow. The key file must be served by the site (`<site>/<key>.txt`)."""
    import json

    urls = [u for u in urls if isinstance(u, str) and u.startswith(("http://", "https://"))][:10000]
    if not urls:
        return {"status": None, "submitted": 0}
    if not re.fullmatch(r"[A-Za-z0-9-]{8,128}", key or ""):
        raise ValueError("IndexNow key must be 8–128 letters, digits or dashes")
    host = urlsplit(urls[0]).hostname
    if not rctx.persist:
        return {"dry_run": True, "status": None, "submitted": len(urls)}
    payload = {"host": host, "key": key, "urlList": urls}
    if key_location:
        payload["keyLocation"] = key_location
    resp = await rctx.fetcher.send("POST", "https://api.indexnow.org/indexnow", content=json.dumps(payload).encode(),
                                   headers={"Content-Type": "application/json; charset=utf-8"})
    if resp.status_code >= 400:
        raise ValueError(f"IndexNow answered {resp.status_code}: {resp.text[:200]}")
    return {"status": resp.status_code, "submitted": len(urls)}


# ---------------------------------------------------------------- content.list / runs.pending
@tool("content.list")
async def content_list(rctx, status: str | None = None, limit: int = 200, q: str | None = None,
                       with_text: bool = False) -> list[dict[str, Any]]:
    """[{id, title, slug, status, summary, seo, quality, images, publications, source_url, created_at, published_at,
    text?}] newest first. `status` filters (draft / approved / published / rejected); `q` is a title substring."""
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.models import ContentItem
    from aentazo.platform.content import primary_format, variant_body

    async with session_factory()() as db:
        stmt = select(ContentItem).where(ContentItem.tenant_id == rctx.tenant.id)
        if status:
            stmt = stmt.where(ContentItem.status == status)
        if q:
            stmt = stmt.where(ContentItem.title.ilike(f"%{q[:100]}%"))
        rows = list((await db.execute(stmt.order_by(ContentItem.created_at.desc()).limit(max(1, min(int(limit), 2000))))).scalars())
    out = []
    for c in rows:
        rec: dict[str, Any] = {"id": str(c.id), "title": c.title, "slug": c.slug, "status": c.status, "summary": c.summary,
                               "seo": c.seo or {}, "quality": c.quality or {}, "images": c.images or [], "publications": c.publications or [],
                               "source_url": c.source_url, "run_id": str(c.run_id) if c.run_id else None,
                               "created_at": c.created_at.isoformat() if c.created_at else None,
                               "published_at": c.published_at.isoformat() if c.published_at else None}
        if with_text:
            fmt = primary_format(c)
            rec["text"] = (variant_body(c, fmt) if fmt else "") or c.source_text or ""
        out.append(rec)
    return out


@tool("runs.pending")
async def runs_pending(rctx, limit: int = 50) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.models import Agent, ContentItem, Pipeline, PipelineRun

    async with session_factory()() as db:
        runs = list((await db.execute(select(PipelineRun).where(PipelineRun.tenant_id == rctx.tenant.id,
                                                                 PipelineRun.status == "awaiting_approval")
                                      .order_by(PipelineRun.created_at.desc()).limit(max(1, min(int(limit), 200))))).scalars())
        out = []
        for r in runs:
            name = None
            if r.pipeline_id:
                p = await db.get(Pipeline, r.pipeline_id)
                name = p.name if p else None
            elif r.agent_id:
                a = await db.get(Agent, r.agent_id)
                name = a.name if a else None
            step = (r.steps or [])[r.resume_step] if r.resume_step is not None and r.resume_step < len(r.steps or []) else {}
            drafts = list((await db.execute(select(ContentItem).where(ContentItem.run_id == r.id, ContentItem.status == "draft"))).scalars())
            out.append({"run_id": str(r.id), "name": name or "Run", "created_at": r.created_at.isoformat() if r.created_at else None,
                        "paused_step": {"agent_name": step.get("agent_name"), "kind": step.get("kind"), "label": step.get("label"),
                                        "logs": (step.get("logs") or [])[-3:], "substeps": step.get("substeps") or []},
                        "items": [{"title": i.get("title"), "url": i.get("url"), "flags": i.get("flags") or [],
                                   "data": {k: v for k, v in (i.get("data") or {}).items() if k in ("seo", "quality", "evidence", "patch", "keyword")}}
                                  for i in (r.items or [])[:20]],
                        "drafts": [{"id": str(c.id), "title": c.title, "slug": c.slug, "summary": c.summary, "seo": c.seo or {},
                                    "quality": c.quality or {}, "images": c.images or []} for c in drafts]})
    return out


@tool("content.hold")
async def content_hold(rctx, content_id: str, hold: dict[str, Any]) -> bool:
    import uuid as _uuid

    from aentazo.core.db import session_factory
    from aentazo.models import ContentItem

    if not rctx.persist:
        return False
    async with session_factory()() as db:
        row = await db.get(ContentItem, _uuid.UUID(content_id))
        if row is None or row.tenant_id != rctx.tenant.id:
            return False
        row.quality = {**(row.quality if isinstance(row.quality, dict) else {}), "publish_hold": hold}
        if row.status == "approved":
            row.status = "draft"  # held = waiting for a person: it shows under "Needs review", never as if it were on its way out
        await db.commit()
    return True


# ---------------------------------------------------------------- gsc.import
GSC_COLUMNS = {"top queries": "query", "query": "query", "queries": "query", "top pages": "page", "page": "page", "pages": "page",
               "clicks": "clicks", "impressions": "impressions", "ctr": "ctr", "position": "position"}


@tool("gsc.import")
async def gsc_import(rctx, csv_text: str) -> list[dict[str, Any]]:
    """Search Console → Performance → Export → CSV (Queries.csv or Pages.csv). Numbers are parsed, never invented."""
    reader = csv.reader(io.StringIO((csv_text or "").lstrip("﻿")))
    rows = list(reader)
    if not rows:
        return []
    header = [GSC_COLUMNS.get(h.strip().lower(), h.strip().lower()) for h in rows[0]]
    if not ({"query", "page"} & set(header)) or "impressions" not in header:
        raise ValueError("Not a Search Console performance export (needs Query or Page, Clicks, Impressions, CTR, Position)")
    out = []
    for raw in rows[1:]:
        rec: dict[str, Any] = {}
        for h, v in zip(header, raw, strict=False):
            v = v.strip()
            if h in ("clicks", "impressions"):
                rec[h] = int(float(v.replace(",", ""))) if v else 0
            elif h == "ctr":
                rec[h] = float(v.rstrip("%")) / 100 if v.endswith("%") else (float(v) if v else 0.0)
            elif h == "position":
                rec[h] = float(v) if v else None
            else:
                rec[h] = v
        if rec.get("query") or rec.get("page"):
            rec["id"] = uuid.uuid5(uuid.NAMESPACE_URL, str(rec.get("page") or rec.get("query"))).hex[:12]
            out.append(rec)
    return out


# ---------------------------------------------------------------- gsc.query
@tool("gsc.query")
async def gsc_query(rctx, dimensions: list[str] | None = None, days: int = 28, rows: int = 1000) -> dict[str, Any]:
    """{connected, property, rows:[{query?, page?, clicks, impressions, ctr, position}]}. `connected` is false (not an
    error) when the workspace has not connected Search Console, so agents can say so instead of failing."""
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.models import Connection
    from aentazo.platform import gsc

    dims = [d for d in (dimensions or ["query", "page"]) if d in ("query", "page", "country", "device", "date")] or ["query"]
    async with session_factory()() as db:
        conn = (await db.execute(select(Connection).where(Connection.tenant_id == rctx.tenant.id, Connection.kind == gsc.KIND)
                                 .order_by(Connection.created_at).limit(1))).scalar_one_or_none()
    if conn is None or not (conn.config or {}).get("property"):
        return {"connected": False, "property": None, "rows": []}
    token = await gsc.access_token(rctx.fetcher, conn)
    out = await gsc.search_analytics(rctx.fetcher, token, conn.config["property"], dimensions=dims, days=int(days), rows=int(rows))
    return {"connected": True, "property": conn.config["property"], "rows": out}


# ---------------------------------------------------------------- backlinks.fetch
@tool("backlinks.fetch")
async def backlinks_fetch(rctx, target: str, kind: str = "domains", limit: int = 500, status: str = "live") -> dict[str, Any]:
    """{connected, items, total, cost}. kind = "domains" (referring domains) or "links" (individual backlinks); status = live | lost | all.
    `connected` is false (not an error) when the workspace has not added DataForSEO, so agents can say so instead of failing."""
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.models import Connection
    from aentazo.platform import dataforseo

    async with session_factory()() as db:
        conn = (await db.execute(select(Connection).where(Connection.tenant_id == rctx.tenant.id, Connection.kind == dataforseo.KIND)
                                 .order_by(Connection.created_at).limit(1))).scalar_one_or_none()
    if conn is None:
        return {"connected": False, "items": [], "total": 0, "cost": 0.0}
    status = status if status in ("live", "lost", "all") else "live"
    if kind == "links":
        out = await dataforseo.backlinks(rctx.fetcher, conn, target, limit=int(limit), status=status)
    else:
        out = await dataforseo.referring_domains(rctx.fetcher, conn, target, limit=int(limit), status=status)
    return {"connected": True, **out}


# ---------------------------------------------------------------- workspace.profile
PROFILE_KEYS = ("website", "brand", "site_type", "site_type_label", "signals", "local", "cities", "courses", "description", "headings",
                "topics", "summary", "audience", "offerings", "features", "pages_read", "brand_kit", "image_library", "platform",
                "answers", "style_samples")


async def load_profile(tenant_id: Any) -> dict[str, Any] | None:
    from aentazo.core.db import session_factory
    from aentazo.models import Tenant

    async with session_factory()() as db:
        t = await db.get(Tenant, tenant_id)
        prof = ((t.settings or {}) if t else {}).get("business_profile")
    return prof if isinstance(prof, dict) else None


@tool("workspace.profile")
async def workspace_profile(rctx, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """profile=None reads the saved profile; a profile saves it in tenant.settings["business_profile"] (known keys only).
    Test runs (persist=False) never save."""
    from datetime import UTC, datetime

    from aentazo.core.db import session_factory
    from aentazo.models import Tenant

    if profile is None:
        return {"profile": await load_profile(rctx.tenant.id), "saved": False}
    clean = {k: profile[k] for k in PROFILE_KEYS if k in profile}
    clean["updated_at"] = datetime.now(UTC).isoformat()
    if not rctx.persist:
        return {"profile": clean, "saved": False}
    async with session_factory()() as db:
        t = await db.get(Tenant, rctx.tenant.id)
        if t is None:
            return {"profile": clean, "saved": False}
        settings = dict(t.settings or {})
        prev = settings.get("business_profile") if isinstance(settings.get("business_profile"), dict) else {}
        # What the client told us (onboarding answers, uploaded templates) survives an agent re-reading the site.
        for key in ("answers", "style_samples"):
            if key not in clean and prev.get(key):
                clean[key] = prev[key]
        uploaded = [x for x in prev.get("image_library") or [] if isinstance(x, dict) and x.get("uploaded")]
        if uploaded:
            site = [x for x in clean.get("image_library") or [] if isinstance(x, dict) and not x.get("uploaded")]
            clean["image_library"] = uploaded + site
        settings["business_profile"] = clean
        t.settings = settings
        await db.commit()
    return {"profile": clean, "saved": True}


# ---------------------------------------------------------------- Lead Generation room tools
async def _lead_conn(rctx, connection_id: str, kinds: tuple[str, ...], label: str):
    """The connection, only when it belongs to this workspace (load_connections filters by tenant) and has the right kind."""
    from aentazo.platform.tools.impl import _connections

    conns = await _connections(rctx, [connection_id]) if connection_id else []
    if not conns:
        raise ValueError(f"The {label} connection no longer exists in this workspace; pick another one in the agent settings")
    if conns[0].kind not in kinds:
        raise ValueError(f"{conns[0].name} is a {conns[0].kind} connection; {label} needs {' or '.join(kinds)}")
    return conns[0]


@tool("email.verify")
async def email_verify(rctx, email: str) -> dict[str, Any]:
    from aentazo.services.emailcheck import verify_email

    return await verify_email(email)


@tool("places.search")
async def places_search(rctx, connection_id: str, query: str, region: str = "", limit: int = 20) -> dict[str, Any]:
    from aentazo.services.leadgen_clients import PLACES_PROVIDERS, places_search as run

    if not (query or "").strip():
        raise ValueError("places.search needs a query")
    conn = await _lead_conn(rctx, connection_id, PLACES_PROVIDERS, "Maps search")
    return await run(conn, query.strip(), (region or "").strip(), limit, rctx.fetcher)


@tool("osm.places")
async def osm_places(rctx, query: str, region: str = "", limit: int = 20) -> dict[str, Any]:
    from aentazo.services.leadgen_clients import osm_places_search

    if not (query or "").strip():
        raise ValueError("osm.places needs a query")
    return await osm_places_search(query.strip(), (region or "").strip(), limit, rctx.fetcher)


@tool("email.send")
async def email_send(rctx, connection_id: str, to: str, subject: str, text: str, reply_to: str | None = None) -> dict[str, Any]:
    from aentazo.platform.connections import send_message
    from aentazo.services.emailcheck import check_syntax

    if not check_syntax(to)[0] or (reply_to and not check_syntax(reply_to)[0]):
        raise ValueError("email.send needs one valid recipient address (and a valid reply_to when given)")
    if not rctx.persist:
        return {"dry_run": True, "ok": False, "message_id": None}
    conn = await _lead_conn(rctx, connection_id, ("email_smtp",), "e-mail")
    res = await send_message(conn, text, subject=" ".join((subject or "").split()) or None, fetcher=rctx.fetcher, to=[to.strip()],
                             reply_to=reply_to)
    return {"ok": bool(res.get("ok")), "message_id": res.get("message_id")}


@tool("campaign.create")
async def campaign_create(rctx, connection_id: str, name: str, variants: list[dict[str, Any]], leads: list[dict[str, Any]],
                          activate: bool = False, steps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    from aentazo.services.leadgen_clients import instantly_create_campaign

    if not rctx.persist:
        return {"dry_run": True, "campaign_id": None, "leads_added": 0, "status": "dry_run"}
    conn = await _lead_conn(rctx, connection_id, ("instantly",), "Instantly")
    return await instantly_create_campaign(conn, name, variants, leads, bool(activate), rctx.fetcher, steps)


@tool("proposal.create")
async def proposal_create(rctx, connection_id: str, name: str, template_id: str, recipient: dict[str, Any], tokens: dict[str, Any] | None = None,
                          send: bool = False) -> dict[str, Any]:
    from aentazo.services.leadgen_clients import pandadoc_create

    if not rctx.persist:
        return {"dry_run": True, "document_id": None, "status": "dry_run", "url": None}
    conn = await _lead_conn(rctx, connection_id, ("pandadoc",), "PandaDoc")
    return await pandadoc_create(conn, name, template_id, recipient or {}, tokens or {}, bool(send), rctx.fetcher)


@tool("brain.search")
async def brain_search(rctx, query: str, limit: int = 8, scope: str | None = None) -> dict[str, Any]:
    """Workspace-scoped by construction: memory.search filters on the calling tenant and on status 'active'."""
    from aentazo.brain import memory
    from aentazo.core.db import session_factory

    limit = max(1, min(int(limit or 8), 50))
    terms = memory._terms(query or "")
    async with session_factory()() as db:
        rows = await memory.search(db, rctx.tenant.id, query or "", scope=memory.check_scope(scope) if scope else None, limit=limit)
    return {"results": [{"id": str(m.id), "kind": m.kind, "title": " ".join(m.text.split())[:80], "text": m.text,
                         "score": memory._score(m.text, terms) if terms else None} for m in rows]}


# ---------------------------------------------------------------- content.variants
TOOLS.setdefault("content.variants", ToolInfo(
    "content.variants", "Save content variants", "Add or replace platform versions (LinkedIn post, X thread, Facebook post, newsletter…) "
    "of an existing content item of this workspace. The article itself is never changed and nothing is published.", "data",
    ["data:write"], _obj(content_id=S, variants=ARR), _obj(saved=N), timeout_s=30))


@tool("content.variants")
async def content_variants(rctx, content_id: str, variants: list[dict[str, Any]]) -> int:
    """`variants` = [{format, body, title?}] with formats from CONTENT_FORMATS; a variant of the same format is replaced, the
    long-form formats (article, blog_post) are never touched. Test runs (persist=False) write nothing and return 0."""
    import uuid as _uuid

    from aentazo.core.db import session_factory
    from aentazo.models import ContentItem
    from aentazo.platform.catalog import CONTENT_FORMATS
    from aentazo.platform.content import make_variant

    if not rctx.persist:
        return 0
    clean = [v for v in variants or [] if isinstance(v, dict) and v.get("format") in CONTENT_FORMATS
             and v.get("format") not in ("article", "blog_post") and str(v.get("body") or "").strip()]
    if not clean:
        return 0
    async with session_factory()() as db:
        row = await db.get(ContentItem, _uuid.UUID(content_id))
        if row is None or row.tenant_id != rctx.tenant.id:
            raise ValueError("That content item does not exist in this workspace")
        new = {v["format"] for v in clean}
        row.variants = [v for v in row.variants or [] if v.get("format") not in new] + [
            make_variant(v["format"], str(v["body"]).strip(), v.get("title")) for v in clean]
        await db.commit()
    return len(clean)
