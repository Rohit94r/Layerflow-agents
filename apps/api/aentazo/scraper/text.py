"""Page text, fingerprints and change detection for the scraper room (pure functions)."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import zlib
from collections import Counter
from typing import Any

from aentazo.platform.extract import parse_html, select
from aentazo.platform.webparse import flatten, structured_entities
from aentazo.services.sanitize import strip_hidden_html
from aentazo.services.text import normalize_space

BLOCK_TAGS = ("p", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "div", "section", "td", "th")
LINE_CAP = 300  # characters kept per line (old and new lines are cut the same way, so they stay comparable)
MAX_LINES = 600

CURRENCY = {"₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR", "$": "USD", "us$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR",
            "£": "GBP", "gbp": "GBP"}
_CUR = r"(?:₹|Rs\.?|INR|US\$|\$|USD|€|EUR|£|GBP)"
_AMOUNT = r"(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
PRICE_BEFORE = re.compile(rf"(?<![\w$€£₹.]){'(' + _CUR + ')'}\s?{_AMOUNT}(?![\d])", re.I)
PRICE_AFTER = re.compile(rf"(?<![\d.,]){_AMOUNT}\s?(USD|EUR|INR|GBP)\b", re.I)


def visible_lines(html: str, *, selector: str | None = None, ignore: list[str] | None = None, strip_chrome: bool = True,
                  max_lines: int = MAX_LINES) -> list[str]:
    """One line per text block of the page (or of the part matched by `selector`). Scripts, styles, hidden elements and
    (by default) navigation and footers are left out; lines matching an `ignore` regex (timestamps, counters) are dropped."""
    tree = parse_html(strip_hidden_html(html or ""))
    drop = "//script|//style|//noscript|//svg|//template|//iframe" + ("|//nav|//footer" if strip_chrome else "")
    for bad in tree.xpath(drop):
        bad.drop_tree()
    roots = select(tree, selector) if selector else [tree]
    patterns = []
    for p in ignore or []:
        try:
            patterns.append(re.compile(p, re.I))
        except re.error:
            continue
    lines: list[str] = []
    for root in roots:
        for el in root.iter(*BLOCK_TAGS):
            if any(child.tag in BLOCK_TAGS for child in el):
                continue  # its blocks are listed on their own
            text = normalize_space(el.text_content())[:LINE_CAP]
            if not text or (lines and lines[-1] == text) or any(p.search(text) for p in patterns):
                continue
            lines.append(text)
            if len(lines) >= max_lines:
                return lines
    return lines


def fingerprint(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(line.lower() for line in lines).encode("utf-8")).hexdigest()[:32]


def parse_title(html: str) -> str:
    tree = parse_html(html or "")
    found = tree.xpath("//title")
    return normalize_space(found[0].text_content()) if found else ""


def headings(html: str, limit: int = 40) -> list[str]:
    tree = parse_html(html or "")
    return [t for h in tree.xpath("//h1|//h2|//h3") if (t := normalize_space(h.text_content())[:160])][:limit]


def prices(lines: list[str], html: str | None = None) -> list[str]:
    """Price-like numbers as "CUR value" strings (sorted, unique): "INR 1999", "USD 19.99". Only numbers written with a
    currency symbol or code count, plus schema.org offers (JSON-LD / microdata) when `html` is given."""
    found: set[str] = set()
    for line in lines:
        for m in PRICE_BEFORE.finditer(line):
            found.add(_price(m.group(1), m.group(2)))
        for m in PRICE_AFTER.finditer(line):
            found.add(_price(m.group(2), m.group(1)))
    if html:
        ents, _src = structured_entities(parse_html(html))
        for ent in ents[:5]:
            flat = flatten(ent)
            cur = str(flat.get("offers.priceCurrency") or flat.get("priceCurrency") or "").upper()
            for key in ("offers.price", "price", "offers.lowPrice", "offers.highPrice"):
                raw = flat.get(key)
                try:
                    value = float(str(raw).replace(",", ""))
                except (TypeError, ValueError):
                    continue
                found.add(f"{cur or '?'} {value:g}")
    found.discard("")
    return sorted(found)


def _price(cur: str, amount: str) -> str:
    try:
        value = float(amount.replace(",", ""))
    except ValueError:
        return ""
    return f"{CURRENCY.get(cur.lower(), cur.upper())} {value:g}"


def diff_lines(old: list[str], new: list[str]) -> dict[str, Any]:
    so, sn = set(old), set(new)
    added = [line for line in new if line not in so]
    removed = [line for line in old if line not in sn]
    return {"added": added, "removed": removed, "changed_lines": len(added) + len(removed),
            "change_pct": round(100 * (len(added) + len(removed)) / max(1, len(old) + len(new)), 1)}


def diff_sets(old: list[str], new: list[str]) -> tuple[list[str], list[str]]:
    """(added, removed) for two lists of short values (headings, prices); order of the new list is kept."""
    co, cn = Counter(old), Counter(new)
    return [v for v in dict.fromkeys(new) if cn[v] > co[v]], [v for v in dict.fromkeys(old) if co[v] > cn[v]]


def pack_lines(lines: list[str]) -> str:
    return base64.b64encode(zlib.compress(json.dumps(lines, ensure_ascii=False).encode("utf-8"), 6)).decode("ascii")


def unpack_lines(blob: str | None) -> list[str] | None:
    if not blob:
        return None
    try:
        data = json.loads(zlib.decompress(base64.b64decode(blob)).decode("utf-8"))
    except (ValueError, zlib.error):
        return None
    return [str(x) for x in data] if isinstance(data, list) else None


def excerpt(lines: list[str], n: int = 5, width: int = 160) -> str:
    return " | ".join(line[:width] for line in lines[:n]) + (f" (+{len(lines) - n} more)" if len(lines) > n else "")


def grounded(value: Any, text: str) -> bool:
    """A model-found value counts only when the page text shows it (numbers by their digits, lists item by item)."""
    flat = (text or "").replace(",", "").lower()
    if isinstance(value, bool) or value in (None, "", []):
        return False
    if isinstance(value, list):
        return all(str(v).lower() in flat for v in value)
    if isinstance(value, int | float):
        for form in {str(int(value)), f"{value:g}", f"{value / 100_000:g}", f"{value / 10_000_000:g}"}:
            if re.search(rf"(?<![\d.]){re.escape(form)}(?![\d])", flat):
                return True
        return False
    return str(value).lower().replace(",", "") in flat
