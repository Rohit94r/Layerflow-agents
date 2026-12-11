"""Brand kit and image library of a website (pure functions over HTML / CSS; no network, no model).

The onboarding agent reads the client's site once and keeps what every later agent needs to look and sound like the
brand: colours, fonts, logo, contact details (emails, phones, socials, address, geo coordinates) and the site's own
pictures with their alt text. Every value is read from the site and carries the page it came from; nothing is
guessed. The image agent uses the library to place the client's OWN photo when one fits a slot (an exact brand match),
and the brand colours / font / logo to render a consistent branded image when nothing fits.

    kit = brand_kit(pages, css_texts)        # pages: [(url, html)], css_texts: [(url, css)]
    lib = image_library(pages)               # [{url, alt, page, words, width, height}]
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

from aentazo.platform.extract import parse_html
from aentazo.services.text import normalize_space

HEX = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
RGB = re.compile(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})")
CSS_VAR = re.compile(r"--([a-zA-Z0-9_-]+)\s*:\s*([^;}{]+)")
FONT_FAMILY = re.compile(r"font-family\s*:\s*([^;}{]+)", re.I)
GOOGLE_FONT = re.compile(r"fonts\.googleapis\.com/css2?\?([^\"'\s>]+)", re.I)
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}\b")
PHONE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
BRAND_VAR = re.compile(r"(?i)(primary|brand|accent|secondary|main|theme|cta|highlight)")
GENERIC_FONTS = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "inherit", "initial", "unset", "ui-sans-serif",
                 "ui-serif", "ui-monospace", "-apple-system", "blinkmacsystemfont", "segoe ui", "roboto", "helvetica neue", "arial",
                 "helvetica", "noto sans", "apple color emoji", "segoe ui emoji", "segoe ui symbol", "noto color emoji", "var",
                 "sans", "liberation sans", "times new roman", "times", "courier new", "courier", "georgia", "verdana", "tahoma"}
SOCIAL = {"facebook.com": "facebook", "instagram.com": "instagram", "linkedin.com": "linkedin", "x.com": "x", "twitter.com": "x",
          "youtube.com": "youtube", "pinterest.com": "pinterest", "tiktok.com": "tiktok", "github.com": "github", "threads.net": "threads"}
SKIP_EMAIL = re.compile(r"(?i)(@example\.(com|org|net)$|@(your)?domain\.|@email\.com$|^(you|name|user)@|sentry|wixpress|\.png$|\.jpe?g$|"
                        r"\.webp$|\.svg$|\.gif$|@2x|@3x|u00)")
LOGO_HINT = re.compile(r"(?i)\blogo\b|brand|site-?title|navbar-brand|custom-logo")
ICON_REL = ("apple-touch-icon", "icon", "shortcut icon", "mask-icon")
LIB_SKIP = re.compile(r"(?i)(sprite|pixel|spacer|blank|tracking|badge|icon|favicon|logo|avatar|gravatar|emoji|loader|placeholder|\.svg($|\?))")


def _hex(value: str) -> str | None:
    v = value.strip().lower()
    m = HEX.fullmatch(v) or HEX.search(v)
    if m:
        h = m.group(0)[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return "#" + h.lower()
    m = RGB.search(v)
    if m:
        r, g, b = (min(255, int(x)) for x in m.groups())
        return f"#{r:02x}{g:02x}{b:02x}"
    return None


def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def saturation(h: str) -> float:
    r, g, b = (c / 255 for c in _rgb(h))
    mx, mn = max(r, g, b), min(r, g, b)
    if mx == mn:
        return 0.0
    light = (mx + mn) / 2
    return (mx - mn) / (2 - mx - mn) if light > 0.5 else (mx - mn) / (mx + mn)


def luminance(h: str) -> float:
    def ch(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _rgb(h)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def is_neutral(h: str) -> bool:
    """White, black and greys are never brand colours."""
    return saturation(h) < 0.18 or luminance(h) > 0.92 or luminance(h) < 0.015


def readable_on(h: str) -> str:
    """Black or white text, whichever reads better on the colour."""
    return "#111111" if luminance(h) > 0.42 else "#ffffff"


def _font_name(raw: str) -> str | None:
    first = raw.split(",")[0].strip().strip("'\"").strip()
    if not first or first.lower() in GENERIC_FONTS or first.startswith("var(") or len(first) > 40:
        return None
    return first


def _google_families(query: str) -> list[str]:
    out = []
    for part in re.split(r"[&;]", unquote(query)):
        if part.startswith("family="):
            for fam in part[7:].split("|"):
                name = fam.split(":")[0].replace("+", " ").strip()
                if name:
                    out.append(name)
    return out


def colours(pages: list[tuple[str, str]], css_texts: list[tuple[str, str]]) -> dict[str, Any]:
    """Brand colours by evidence strength: <meta name=theme-color>, CSS variables named primary/brand/accent, then the
    most used saturated colours across the site's CSS and inline styles. Neutrals are dropped."""
    evidence: list[dict[str, str]] = []
    strong: list[str] = []
    for url, html in pages:
        tree = parse_html(html)
        for v in tree.xpath("//meta[@name='theme-color' or @name='msapplication-TileColor']/@content"):
            h = _hex(v)
            if h and not is_neutral(h) and h not in strong:
                strong.append(h)
                evidence.append({"value": h, "found_on": url, "why": "theme-color meta tag"})
    css_all = [(u, c) for u, c in css_texts]
    for url, html in pages:
        tree = parse_html(html)
        inline = "\n".join(tree.xpath("//style/text()")) + "\n" + "\n".join(f"x{{{s}}}" for s in tree.xpath("//@style"))
        css_all.append((url, inline))
    for url, css in css_all:
        for name, value in CSS_VAR.findall(css or ""):
            if BRAND_VAR.search(name):
                h = _hex(value)
                if h and not is_neutral(h) and h not in strong:
                    strong.append(h)
                    evidence.append({"value": h, "found_on": url, "why": f"CSS variable --{name}"})
    counts: Counter[str] = Counter()
    where: dict[str, str] = {}
    for url, css in css_all:
        for raw in HEX.findall(css or "") + [f"rgb({a},{b},{c})" for a, b, c in RGB.findall(css or "")]:
            h = _hex(raw)
            if h and not is_neutral(h):
                counts[h] += 1
                where.setdefault(h, url)
    frequent = [h for h, _ in counts.most_common(12)]
    for h in frequent[:4]:
        if h not in strong:
            evidence.append({"value": h, "found_on": where[h], "why": f"used {counts[h]} time(s) in the site's styles"})
    palette = list(dict.fromkeys(strong + frequent))[:6]
    primary = palette[0] if palette else None
    secondary = next((h for h in palette[1:] if _distance(h, primary) > 80), None) if primary else None
    return {"primary": primary, "secondary": secondary, "palette": palette, "text_on_primary": readable_on(primary) if primary else None,
            "evidence": evidence[:10]}


def _distance(a: str, b: str | None) -> float:
    if not b:
        return 999.0
    return sum((x - y) ** 2 for x, y in zip(_rgb(a), _rgb(b), strict=True)) ** 0.5


def fonts(pages: list[tuple[str, str]], css_texts: list[tuple[str, str]]) -> dict[str, Any]:
    """Heading and body font: Google Fonts the pages load first, then the most declared font-family."""
    evidence: list[dict[str, str]] = []
    google: list[str] = []
    for url, html in pages:
        for q in GOOGLE_FONT.findall(html or ""):
            for fam in _google_families(q):
                if fam not in google:
                    google.append(fam)
                    evidence.append({"value": fam, "found_on": url, "why": "loaded from Google Fonts"})
    counts: Counter[str] = Counter()
    heading_counts: Counter[str] = Counter()
    for url, css in css_texts + [(u, "\n".join(parse_html(h).xpath("//style/text()"))) for u, h in pages]:
        for block in re.findall(r"([^{}]+)\{([^{}]*)\}", css or ""):
            selector, body = block
            for raw in FONT_FAMILY.findall(body):
                name = _font_name(raw)
                if not name:
                    continue
                counts[name] += 1
                if re.search(r"(?i)\bh[1-3]\b|heading|title|display", selector):
                    heading_counts[name] += 1
    declared = [n for n, _ in counts.most_common(5)]
    body = google[0] if google else (declared[0] if declared else None)
    heading = (heading_counts.most_common(1)[0][0] if heading_counts else None) or (google[1] if len(google) > 1 else body)
    for n in declared[:2]:
        if n not in google:
            evidence.append({"value": n, "found_on": "site styles", "why": f"declared {counts[n]} time(s) as font-family"})
    return {"heading": heading, "body": body, "google_fonts": google[:4], "all": list(dict.fromkeys(google + declared))[:6],
            "evidence": evidence[:8]}


def logo(pages: list[tuple[str, str]]) -> dict[str, Any]:
    """The logo: an <img> marked as logo in the header, else JSON-LD Organization.logo, else the apple-touch-icon."""
    for url, html in pages[:3]:
        tree = parse_html(html)
        for img in tree.xpath("//header//img | //nav//img | //*[contains(@class,'logo') or contains(@id,'logo')]//img | //img"):
            attrs = " ".join(str(img.get(a) or "") for a in ("class", "id", "alt", "src"))
            parent = " ".join(str(p.get("class") or "") + " " + str(p.get("id") or "") for p in img.iterancestors() if p is not None)[:400]
            if LOGO_HINT.search(attrs) or LOGO_HINT.search(parent):
                src = img.get("src") or img.get("data-src")
                if src and not src.startswith("data:"):
                    return {"url": urljoin(url, src), "found_on": url, "why": "image marked as logo"}
        for block in jsonld_blocks(html):
            lg = block.get("logo")
            lg = lg.get("url") if isinstance(lg, dict) else lg
            if isinstance(lg, str) and lg:
                return {"url": urljoin(url, lg), "found_on": url, "why": "JSON-LD Organization.logo"}
    for url, html in pages[:1]:
        tree = parse_html(html)
        for rel in ICON_REL:
            for href in tree.xpath(f"//link[translate(@rel,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='{rel}']/@href"):
                return {"url": urljoin(url, href), "found_on": url, "why": f"{rel} link"}
    return {"url": None, "found_on": None, "why": "no logo found"}


def jsonld_blocks(html: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in parse_html(html).xpath("//script[@type='application/ld+json']/text()"):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop(0)
            if isinstance(d, dict):
                out.append(d)
                stack += [v for v in d.get("@graph") or [] if isinstance(v, dict)]
    return out


def contacts(pages: list[tuple[str, str]]) -> dict[str, Any]:
    """Emails, phone numbers, social profiles, postal address and coordinates the site itself publishes."""
    emails: dict[str, str] = {}
    phones: dict[str, str] = {}
    socials: dict[str, str] = {}
    address: dict[str, Any] | None = None
    geo: dict[str, Any] | None = None
    for url, html in pages:
        tree = parse_html(html)
        for href in tree.xpath("//a/@href"):
            h = str(href).strip()
            if h.lower().startswith("mailto:"):
                e = h[7:].split("?")[0].strip().lower()
                if EMAIL.fullmatch(e) and not SKIP_EMAIL.search(e):
                    emails.setdefault(e, url)
            elif h.lower().startswith("tel:"):
                p = re.sub(r"[^\d+]", "", h[4:])
                if 8 <= len(p.lstrip("+")) <= 15:
                    phones.setdefault(p, url)
            else:
                host = (urlsplit(h).hostname or "").lower().removeprefix("www.")
                for dom, name in SOCIAL.items():
                    if host == dom or host.endswith("." + dom):
                        path = urlsplit(h).path.strip("/")
                        if path and not re.match(r"(?i)^(share|sharer|intent|dialog|plugins)", path):
                            socials.setdefault(name, h.split("?")[0])
        text = " ".join(tree.xpath("//footer//text() | //address//text()"))
        for e in EMAIL.findall(text):
            if not SKIP_EMAIL.search(e):
                emails.setdefault(e.lower(), url)
        for block in jsonld_blocks(html):
            for key in ("email",):
                v = block.get(key)
                if isinstance(v, str) and EMAIL.fullmatch(v.replace("mailto:", "")):
                    emails.setdefault(v.replace("mailto:", "").lower(), url)
            v = block.get("telephone")
            if isinstance(v, str):
                p = re.sub(r"[^\d+]", "", v)
                if 8 <= len(p.lstrip("+")) <= 15:
                    phones.setdefault(p, url)
            adr = block.get("address")
            if address is None and isinstance(adr, dict) and (adr.get("streetAddress") or adr.get("addressLocality")):
                address = {k: adr.get(k) for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode", "addressCountry")
                           if adr.get(k)} | {"found_on": url}
            g = block.get("geo")
            if geo is None and isinstance(g, dict) and g.get("latitude") and g.get("longitude"):
                geo = {"latitude": g["latitude"], "longitude": g["longitude"], "found_on": url}
            for s in block.get("sameAs") or []:
                host = (urlsplit(str(s)).hostname or "").lower().removeprefix("www.")
                for dom, name in SOCIAL.items():
                    if host == dom or host.endswith("." + dom):
                        socials.setdefault(name, str(s))
        if address is None:
            adr_text = normalize_space(" ".join(tree.xpath("//address//text()")))
            if 10 <= len(adr_text) <= 300:
                address = {"text": adr_text, "found_on": url}
    return {"emails": [{"value": e, "found_on": u} for e, u in list(emails.items())[:6]],
            "phones": [{"value": p, "found_on": u} for p, u in list(phones.items())[:6]],
            "socials": socials, "address": address, "geo": geo}


def brand_kit(pages: list[tuple[str, str]], css_texts: list[tuple[str, str]] | None = None, *, brand: str | None = None) -> dict[str, Any]:
    css = list(css_texts or [])
    return {"name": brand, "colors": colours(pages, css), "fonts": fonts(pages, css), "logo": logo(pages), "contacts": contacts(pages)}


def stylesheets(pages: list[tuple[str, str]], limit: int = 3) -> list[str]:
    """Same-site stylesheet URLs of the first pages (the brand CSS), at most `limit`."""
    out: list[str] = []
    for url, html in pages[:2]:
        host = (urlsplit(url).hostname or "").removeprefix("www.")
        for href in parse_html(html).xpath("//link[contains(translate(@rel,'STYLESHEET','stylesheet'),'stylesheet')]/@href"):
            full = urljoin(url, str(href))
            h = (urlsplit(full).hostname or "").removeprefix("www.")
            if (h == host or h.endswith("." + host)) and full not in out:
                out.append(full)
    return out[:limit]


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2]


def image_library(pages: list[tuple[str, str]], limit: int = 200, min_width: int = 300) -> list[dict[str, Any]]:
    """The site's own content pictures with what describes them (alt, file name, caption, nearby heading). Logos,
    icons, sprites and tiny images are left out. Used to place the client's real photo when it fits a slot."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for url, html in pages:
        tree = parse_html(html)
        for img in tree.xpath("//img | //meta[@property='og:image']"):
            if img.tag == "meta":
                src, alt = img.get("content"), ""
            else:
                src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
                srcset = img.get("srcset") or img.get("data-srcset")
                if srcset:
                    best = sorted(((p.strip().split() + ["0w"])[:2] for p in srcset.split(",") if p.strip()),
                                  key=lambda t: int(re.sub(r"\D", "", t[1]) or 0))
                    if best:
                        src = best[-1][0]
                alt = normalize_space(img.get("alt") or img.get("title") or "")
            if not src or src.startswith("data:"):
                continue
            full = urljoin(url, src).split("#")[0]
            if full in seen or LIB_SKIP.search(full) or LIB_SKIP.search(alt or "_"):
                continue
            try:
                w = int(re.sub(r"\D", "", str(img.get("width") or "")) or 0)
                h = int(re.sub(r"\D", "", str(img.get("height") or "")) or 0)
            except ValueError:
                w = h = 0
            if w and w < min_width:
                continue
            caption = ""
            fig = next((a for a in img.iterancestors("figure")), None)
            if fig is not None:
                caption = normalize_space(" ".join(fig.xpath(".//figcaption//text()")))
            heading = ""
            prev = img.xpath("preceding::*[self::h1 or self::h2 or self::h3][1]")
            if prev:
                heading = normalize_space(prev[0].text_content())[:120]
            name = re.sub(r"[-_]+", " ", unquote(urlsplit(full).path.rsplit("/", 1)[-1]).rsplit(".", 1)[0])
            words = list(dict.fromkeys(_words(alt) + _words(caption) + _words(name) + _words(heading)))
            if not words:
                continue
            seen.add(full)
            out.append({"url": full, "alt": alt or caption, "page": url, "caption": caption, "heading": heading, "file_words": _words(name),
                        "words": words[:30], "width": w or None, "height": h or None})
            if len(out) >= limit:
                return out
    return out
