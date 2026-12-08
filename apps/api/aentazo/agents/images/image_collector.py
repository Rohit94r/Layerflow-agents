"""Image Collector (@self step): the images of the pages the team read (url_source → page_fetch), saved to the images library.

For every page: <img src/srcset/data-src>, <picture>, og:image / twitter:image / rel=image_src and (option) inline CSS backgrounds,
each with its absolute URL, page URL, alt, title, declared width/height, file format (URL, then the server's content type), and
byte size and HTTP status from `image.probe` (headers only; at most `max_probe` images per run, the rest are listed unmeasured).
Images smaller than `min_width` / `min_height` as declared (icons, tracking pixels) are skipped and counted.

Licences are never guessed: a licence is recorded only when the page states one (rel=license, a Creative Commons link, or a
licence link inside the image's own <figure>) and the record says where it was stated and whether it covers the image or the page.
`dedupe_visual` fingerprints images with the perceptual-hash tool and marks near-duplicates (duplicate_of); the first copy stays.
`download_to_media` copies an image into the workspace media folder ONLY when it is on the workspace's own site (`site_url` /
workspace domain / `own_domains`) or openly licensed (CC0, public domain, CC BY, CC BY-SA) by a licence that covers it; everything
else stays a link. One record per distinct image URL goes to the images library dataset."""

from __future__ import annotations

from collections import Counter
from typing import Any

from aentazo.core.db import utcnow
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.platform.media import HAMMING_DUPLICATE, hamming
from aentazo.queue.jobs import RetryableError
from aentazo.scraper import discover, images
from aentazo.scraper.probe import probe_many
from aentazo.services.fetcher import FetchError

DOWNLOADABLE = {"jpg", "png", "webp", "gif"}


def own_hosts(call: AgentCall) -> set[str]:
    """The workspace's own site (site_url setting or workspace domain) plus `own_domains` (CDNs, subdomains)."""
    hosts = {str(d).strip().lower().removeprefix("www.") for d in call.setting("own_domains", []) or [] if str(d).strip()}
    if call.site_url():
        hosts.add(discover.host(call.site_url()))
    return {h for h in hosts if h}


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    cache: dict[str, str] = call.scratch.get("html") or {}
    min_w, min_h = int(call.setting("min_width", 32)), int(call.setting("min_height", 32))
    css_bg = bool(call.setting("include_css_backgrounds", False))
    dataset = str(call.setting("images_dataset", "") or "")
    own = own_hosts(call)
    now = utcnow().isoformat(timespec="seconds")

    found: dict[str, dict[str, Any]] = {}
    pages = skipped_tiny = failed_pages = 0
    for it in items:
        if not it.url or it.data.get("passthrough"):
            continue
        if it.data.get("fetched") is False:
            failed_pages += 1
            continue
        html = cache.get(it.url) or cache.get(it.data.get("final_url") or "")
        if html is None:
            continue
        pages += 1
        base = it.data.get("final_url") or it.url
        page_lic = images.page_license(html, base)
        fig_lic = images.figure_licenses(html, base)
        for occ in images.extract_images(html, base, css_backgrounds=css_bg):
            w, h = occ.get("width"), occ.get("height")
            if (w and w < min_w) or (h and h < min_h):
                skipped_tiny += 1
                continue
            rec = found.get(occ["url"])
            if rec is not None:
                rec["pages_count"] += 1
                continue
            lic = fig_lic.get(occ["url"]) or page_lic
            hint = None
            if lic["license"]:
                hint = f"{lic['license']} (stated by a {lic['stated_by']}, covers the {lic['scope']})"
            elif lic["license_url"]:
                hint = f"{lic['stated_by']}: {lic['license_url']}"
            found[occ["url"]] = {
                "url": occ["url"], "page_url": it.url, "alt": occ["alt"] or "", "title": occ["title"] or "", "width": w, "height": h,
                "format": images.file_format(occ["url"]), "bytes": None, "content_type": "", "status": None, "source": occ["source"],
                "pages_count": 1, "hash": "", "duplicate_of": "", "license": lic["license"] or "", "license_url": lic["license_url"] or "",
                "license_scope": lic["scope"] if lic["license"] else "", "license_hint": hint or "",
                "own_site": images.is_own(occ["url"], own), "open_licensed": bool(lic["open_license"]) and (
                    lic["scope"] == "image" or discover.host(occ["url"]) == discover.host(it.url)),
                "media_url": "", "found_at": now, "_page_host": discover.host(it.url)}
    if not pages:
        call.notes.append("No pages were read: add pages to the settings, switch the sitemap on or pick a source dataset")
        await call.log("No pages read", "warn")
        return []

    urls = list(found)
    if call.setting("measure_size", True):
        probes, unmeasured = await probe_many(call, urls, max(0, int(call.setting("max_probe", 100))))
        for u, p in probes.items():
            rec = found[u]
            rec.update(status=p.get("status"), bytes=p.get("bytes"), content_type=p.get("content_type") or "")
            rec["format"] = images.file_format(u, p.get("content_type")) or rec["format"]
        if unmeasured:
            call.notes.append(f"{unmeasured} image(s) were not measured (max_probe = {call.setting('max_probe', 100)}, or the server did not answer)")

    dupes = 0
    if call.setting("dedupe_visual", False):
        limit = max(0, int(call.setting("max_hash", 50)))
        kept: list[tuple[str, str]] = []
        for u in urls[:limit]:
            if found[u]["format"] not in DOWNLOADABLE:
                continue
            try:
                res = await call.tool("image.hash", summary=lambda r: {"hash": r.get("hash")}, url=u)
            except (FetchError, RetryableError, ValueError) as exc:
                await call.log(f"Image not fingerprinted: {u[:90]} ({str(exc)[:80]})", "warn")
                continue
            hsh = res.get("hash")
            if not hsh:
                continue
            found[u]["hash"] = hsh
            twin = next((ku for kh, ku in kept if hamming(hsh, kh) <= HAMMING_DUPLICATE), None)
            if twin:
                found[u]["duplicate_of"] = twin
                dupes += 1
            else:
                kept.append((hsh, u))
        if len(urls) > limit:
            call.notes.append(f"{len(urls) - limit} image(s) were not fingerprinted (max_hash = {limit})")

    downloaded = 0
    if call.setting("download_to_media", False):
        cap = max(0, int(call.setting("max_downloads", 25)))
        for u in urls:
            r = found[u]
            if downloaded >= cap:
                break
            if r["duplicate_of"] or r["format"] not in DOWNLOADABLE or not (r["own_site"] or r["open_licensed"]):
                continue
            try:
                up = await call.tool("image.upload", summary=lambda x: {"bytes": x.get("bytes")}, url=u, alt=r["alt"] or None,
                                     credit=r["_page_host"] or None, license=r["license"] or None)
            except (FetchError, RetryableError, ValueError) as exc:
                await call.log(f"Not downloaded: {u[:90]} ({str(exc)[:100]})", "warn")
                continue
            if up.get("url") and up.get("path"):  # a dry run (test run) copies nothing
                r["media_url"] = up["url"]
                downloaded += 1
        if downloaded >= cap:
            call.notes.append(f"Download limit reached ({cap}); the other eligible images stay links")

    out: list[FlowItem] = []
    records: list[tuple[dict[str, Any], str]] = []
    for u, r in found.items():
        r.pop("_page_host", None)
        out.append(FlowItem(title=(r["alt"] or images.filename(u))[:120], url=u, image_url=u, data={**r, "source_url": r["page_url"]}))
        records.append((r, r["page_url"]))
    saved = None
    if dataset and records:
        saved = await call.tool("dataset.upsert", summary=lambda r: dict(r), dataset_id=dataset, records=records)
    elif records:
        call.notes.append("No images dataset configured: the images are on this run only")

    fmt = Counter((r["format"] or "unknown") for r in found.values())
    report = [f"# {call.primary.name}", "", f"- Pages read: **{pages}**" + (f" (failed: {failed_pages})" if failed_pages else ""),
              f"- Distinct images: **{len(found)}** (tiny icons skipped: {skipped_tiny})",
              "- Formats: " + (", ".join(f"{k} × {n}" for k, n in fmt.most_common()) or "none"),
              f"- On your own site: **{sum(1 for r in found.values() if r['own_site'])}** · without alt text: **{sum(1 for r in found.values() if not r['alt'])}**",
              f"- With a licence stated by the page: **{sum(1 for r in found.values() if r['license'])}** (openly licensed: "
              f"{sum(1 for r in found.values() if r['open_licensed'])}). Images without a stated licence are NOT free to reuse."]
    if dupes:
        report.append(f"- Near-duplicates (perceptual hash): **{dupes}**")
    if call.setting("download_to_media", False):
        report.append(f"- Copied to workspace media: **{downloaded}**" + (" (test run: nothing is written)" if not call.persist else ""))
    if saved:
        report.append(f"- Library: {saved.get('created', 0)} new, {saved.get('updated', 0)} updated")
    call.output("report", "\n".join(report))
    await call.log(f"{len(found)} image(s) from {pages} page(s)")
    return out
