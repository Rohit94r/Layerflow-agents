"""image_audit: image SEO findings for the pages of the client's own site (url_source → page_fetch → here).

Rules first (aentazo.scraper.images.audit_image): missing / empty / filename-like / generic / too long / keyword-stuffed alt text,
missing width and height (layout shift), eager loading below the fold and lazy loading of the first image, legacy formats (JPG/PNG/GIF
where WebP/AVIF would do, unless a <picture> source or the server's content type already says modern), oversized files
(`max_image_kb`), non-descriptive file names and broken images. File sizes come from `image.probe` (headers only; at most
`max_probe` images per run, the others are audited without the size rules and listed in the notes). Pages outside the own site
(site_url / workspace domain / own_domains) are skipped when the own site is known.

One item per distinct image URL (the worst occurrence wins; page_count and example pages are kept): issues [{check, severity, detail,
fix}], severity (critical / major / minor / ok), `fixes`. Images whose alt text is missing or poor get an `image_candidates` entry
for the next step (alt_text_write), at most `alt_suggestions_max` per run; the model only writes the suggestion, the rules decided
that one is needed."""

from __future__ import annotations

import re
from typing import Any

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.scraper import discover, images
from aentazo.scraper.probe import probe_many

ALT_CHECKS = {"missing_alt", "empty_alt", "poor_alt", "alt_keyword_stuffing"}


def hint_for(occ: dict[str, Any]) -> str:
    """What the page itself says about the image (never the file name of a camera shot)."""
    if occ.get("title"):
        return str(occ["title"])
    if occ.get("caption"):
        return str(occ["caption"])[:160]
    stem = re.sub(r"[-_]+", " ", images.filename(occ["url"]).rsplit(".", 1)[0]).strip()
    return "" if images.bad_filename(occ["url"]) or len(stem) < 4 else stem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    cache: dict[str, str] = call.scratch.get("html") or {}
    own = {str(d).strip().lower().removeprefix("www.") for d in call.setting("own_domains", []) or [] if str(d).strip()}
    if call.site_url():
        own.add(discover.host(call.site_url()))
    above = max(0, int(call.setting("above_fold_images", 2)))
    max_bytes = max(1, int(call.setting("max_image_kb", 200))) * 1024
    max_alt = max(20, int(call.setting("max_alt_length", 125)))
    css_bg = bool(call.setting("include_css_backgrounds", False))

    occs: dict[str, list[dict[str, Any]]] = {}
    titles: dict[str, str] = {}
    pages = skipped_pages = 0
    for it in items:
        if not it.url or it.data.get("passthrough") or it.data.get("fetched") is False:
            continue
        if own and not images.is_own(it.url, own):
            skipped_pages += 1
            continue
        html = cache.get(it.url) or cache.get(it.data.get("final_url") or "")
        if html is None:
            continue
        pages += 1
        titles[it.url] = it.title if it.title != it.url else ""
        for occ in images.extract_images(html, it.data.get("final_url") or it.url, css_backgrounds=css_bg):
            if occ["source"] in ("img", "srcset", "picture", "css-background"):  # declared social images have nothing to audit here
                occs.setdefault(occ["url"], []).append({**occ, "page_url": it.url})
    if skipped_pages:
        await call.log(f"{skipped_pages} page(s) are not on your own site and were skipped", "warn")
        call.notes.append(f"{skipped_pages} page(s) outside your own website were not audited")
    if not occs:
        call.notes.append("No images found on the pages that were read" if pages else "No pages were read: check the website URL (site_url) and its sitemap")
        await call.log("No images to audit", "warn")
        return []

    probes, unmeasured = await probe_many(call, list(occs), max(0, int(call.setting("max_probe", 150))))
    if unmeasured:
        call.notes.append(f"{unmeasured} image(s) were audited without file size and status (max_probe, or the server did not answer)")

    rank = {"critical": 0, "major": 1, "minor": 2, "ok": 3}
    out: list[FlowItem] = []
    for url, group in occs.items():
        probe = probes.get(url)
        best: tuple[dict[str, Any], list[dict[str, str]]] | None = None
        for occ in group:
            iss = images.audit_image(occ, probe, max_bytes=max_bytes, above_fold=above, max_alt=max_alt)
            if best is None or rank[images.worst(iss)] < rank[images.worst(best[1])]:
                best = (occ, iss)
        occ, iss = best  # type: ignore[misc]
        sev = images.worst(iss)
        data: dict[str, Any] = {
            "url": url, "page_url": occ["page_url"], "page_count": len({o["page_url"] for o in group}), "example_pages": sorted({o["page_url"] for o in group})[:3],
            "alt": occ.get("alt"), "width": occ.get("width"), "height": occ.get("height"), "position": occ.get("position"),
            "format": images.file_format(url, (probe or {}).get("content_type")), "bytes": (probe or {}).get("bytes"),
            "status": (probe or {}).get("status"), "issues": iss, "severity": sev, "fixes": "; ".join(i["fix"] for i in iss),
            "source_url": occ["page_url"],
        }
        it = FlowItem(title=titles.get(occ["page_url"]) or occ.get("heading") or images.filename(url), url=url, image_url=url, data=data)
        if {i["check"] for i in iss} & ALT_CHECKS:
            data["needs_alt"] = True
            purpose = occ.get("heading") or titles.get(occ["page_url"]) or ""
            data["image_slots"] = [{"slot": "img", "purpose": purpose[:120], "after_heading": ""}]
            data["image_candidates"] = {"img": [{"url": url, "alt": hint_for(occ)}]}
        out.append(it)
    out.sort(key=lambda i: (rank[i.data["severity"]], -i.data["page_count"], i.url or ""))
    cap = max(0, int(call.setting("alt_suggestions_max", 25)))
    needing = [i for i in out if i.data.get("needs_alt")]
    for i in needing[cap:]:
        i.data.pop("image_candidates", None)
        i.data.pop("image_slots", None)
    if len(needing) > cap:
        call.notes.append(f"Alt text suggestions were written for {cap} of {len(needing)} images (alt_suggestions_max)")
    await call.log(f"{len(out)} image(s) audited on {pages} page(s): " + ", ".join(
        f"{sum(1 for i in out if i.data['severity'] == s)} {s}" for s in ("critical", "major", "minor", "ok")))
    return out
