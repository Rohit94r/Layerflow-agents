"""Post-publish verification: compare the LIVE page with the metadata we stored for it (title, meta description,
canonical, Open Graph, JSON-LD types). Pure functions over HTML; fetching is done by the live_verify sub-agent
through the tool registry."""

from __future__ import annotations

import re
from typing import Any

from aentazo.services.htmlmeta import parse_page


def _same(a: Any, b: Any) -> bool:
    def norm(v: Any) -> str:
        return re.sub(r"\s+", " ", str(v or "")).strip().casefold()

    return norm(a) == norm(b)


def _url(u: Any) -> str:
    s = str(u or "").strip()
    s = s.split("#", 1)[0]
    return s[:-1] if s.endswith("/") and s.count("/") > 3 else s


def jsonld_types(blocks: Any) -> list[str]:
    """@type values of stored JSON-LD (a block, a list of blocks or an @graph)."""
    out: list[str] = []
    items = blocks if isinstance(blocks, list) else [blocks] if isinstance(blocks, dict) else []
    for b in items:
        if not isinstance(b, dict):
            continue
        if isinstance(b.get("@graph"), list):
            out += jsonld_types(b["@graph"])
            continue
        t = b.get("@type")
        out += [str(x) for x in t] if isinstance(t, list) else [str(t)] if t else []
    return list(dict.fromkeys(out))


def expected_image(seo: dict[str, Any], fallback: str | None = None) -> str | None:
    og = seo.get("og") if isinstance(seo.get("og"), dict) else {}
    return og.get("image") or fallback


def compare(html: str, url: str, seo: dict[str, Any]) -> dict[str, Any]:
    """{live: {...}, checked: [fields compared], mismatches: ["title: live '…' ≠ stored '…'", …]}.
    Only values we actually stored are compared; nothing is assumed."""
    m = parse_page(html or "", url)
    og_live = m.og or {}
    og = seo.get("og") if isinstance(seo.get("og"), dict) else {}
    live = {"title": m.title, "meta_description": m.meta_description, "canonical": m.canonical,
            "og_title": og_live.get("og:title"), "og_description": og_live.get("og:description"), "og_image": og_live.get("og:image"),
            "jsonld_types": list(m.jsonld_types)}
    checked: list[str] = []
    mismatches: list[str] = []

    def check(name: str, live_value: Any, stored: Any, *, url_compare: bool = False) -> None:
        if stored in (None, "", []):
            return
        checked.append(name)
        if live_value in (None, ""):
            mismatches.append(f"{name}: missing on the live page (stored '{str(stored)[:120]}')")
        elif not (_url(live_value) == _url(stored) if url_compare else _same(live_value, stored)):
            mismatches.append(f"{name}: live '{str(live_value)[:120]}' ≠ stored '{str(stored)[:120]}'")

    check("title", m.title, seo.get("title_tag"))
    check("meta_description", m.meta_description, seo.get("meta_description"))
    check("canonical", m.canonical, seo.get("canonical_url") or seo.get("canonical"), url_compare=True)
    check("og:title", og_live.get("og:title"), og.get("title"))
    check("og:description", og_live.get("og:description"), og.get("description"))
    check("og:image", og_live.get("og:image"), og.get("image"), url_compare=True)
    stored_types = jsonld_types(seo.get("json_ld"))
    if stored_types:
        checked.append("json_ld")
        missing = [t for t in stored_types if t not in m.jsonld_types]
        if missing:
            mismatches.append(f"json_ld: type(s) {', '.join(missing)} not on the live page (live: {', '.join(m.jsonld_types) or 'none'})")
    return {"live": live, "checked": checked, "mismatches": mismatches}
