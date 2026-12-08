"""Images of a page and the image SEO rules (pure functions over HTML; no network, no model).

`extract_images` lists every image a page declares (<img src/srcset/data-src>, <picture>, og:image, twitter:image,
rel=image_src and, when asked, inline CSS backgrounds) in document order with the attributes an auditor needs.
`page_license` reports a licence only when the page states one (rel=license or a Creative Commons link) and says where
it was stated. `audit_image` applies the rules and returns every issue with a severity and a concrete fix."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from aentazo.platform.extract import parse_html
from aentazo.platform.media import is_open, normalize_license
from aentazo.services.text import normalize_space

SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2}
LEGACY = {"jpg", "jpeg", "png", "bmp", "gif"}
MODERN = {"webp", "avif", "svg"}
FORMATS = {"jpg", "jpeg", "png", "gif", "webp", "avif", "svg", "bmp", "ico", "tiff"}
TYPE_FORMAT = {"image/jpeg": "jpg", "image/jpg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/avif": "avif",
               "image/svg+xml": "svg", "image/bmp": "bmp", "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico"}
LAZY_ATTRS = ("data-src", "data-lazy-src", "data-original", "data-lazy")
GENERIC_ALT = {"image", "img", "photo", "picture", "pic", "graphic", "banner", "icon", "logo", "untitled", "thumbnail", "thumb", "placeholder", "spacer"}
FILENAME_ALT = re.compile(r"^[\w\-. ()]+\.(jpe?g|png|gif|webp|avif|svg|bmp)$", re.I)
CAMERA_NAME = re.compile(r"^(img|dsc|dscn|dscf|pxl|mvimg|screenshot|screen[- _]?shot|image|photo|pic|picture|untitled|banner|download|unnamed|"
                         r"whatsapp[- _]image)[-_ ()]*\d*([-_ ()]*\d+)*$", re.I)
HASHY_NAME = re.compile(r"^(?:[0-9a-f]{16,}|\d{5,})$", re.I)
STOP = {"the", "and", "for", "with", "from", "that", "this", "your", "our", "are", "you", "best", "new", "all"}
CSS_BG = re.compile(r"background(?:-image)?\s*:[^;\"']*url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", re.I)


def _int(v: Any) -> int | None:
    m = re.match(r"^\s*(\d{1,5})(?:\.\d+)?\s*(?:px)?\s*$", str(v or ""))
    return int(m.group(1)) if m and int(m.group(1)) > 0 else None


def absolute(raw: str | None, base: str) -> str | None:
    value = (raw or "").strip()
    if not value or value.startswith(("data:", "javascript:", "blob:", "#")):
        return None
    if value.startswith("//"):
        value = "https:" + value
    url = urljoin(base, value).split("#")[0]
    return url if urlsplit(url).scheme in ("http", "https") and urlsplit(url).hostname else None


def parse_srcset(raw: str | None, base: str) -> list[tuple[str, int]]:
    """[(absolute url, width or density*1000)] largest last."""
    out: list[tuple[str, int]] = []
    for part in (raw or "").split(","):
        bits = part.strip().split()
        if not bits:
            continue
        url = absolute(bits[0], base)
        if not url:
            continue
        size = 0
        if len(bits) > 1:
            m = re.match(r"^(\d+(?:\.\d+)?)([wx])$", bits[1])
            if m:
                size = int(float(m.group(1)) * (1000 if m.group(2) == "x" else 1))
        out.append((url, size))
    return sorted(out, key=lambda t: t[1])


def filename(url: str) -> str:
    return unquote(urlsplit(url).path.rsplit("/", 1)[-1])


def file_format(url: str, content_type: str | None = None) -> str | None:
    ct = TYPE_FORMAT.get((content_type or "").split(";")[0].strip().lower())
    if ct:
        return ct
    name = filename(url)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in FORMATS:
        return "jpg" if ext == "jpeg" else ext
    q = parse_qs(urlsplit(url).query)
    for k in ("format", "fm", "f", "output"):
        v = (q.get(k) or [""])[0].lower()
        if v in FORMATS:
            return "jpg" if v == "jpeg" else v
    return None


def extract_images(html: str, page_url: str, *, css_backgrounds: bool = False) -> list[dict[str, Any]]:
    """Every declared image of the page, in document order. Inline `data:` images are not listed (they have no URL)."""
    tree = parse_html(html or "")
    out: list[dict[str, Any]] = []
    index = 0
    for img in tree.iter("img"):
        picture = next((a for a in img.iterancestors() if a.tag == "picture"), None)
        sources = list(picture.iterchildren("source")) if picture is not None else []
        srcset = parse_srcset(img.get("srcset") or img.get("data-srcset"), page_url)
        for s in sources:
            srcset += parse_srcset(s.get("srcset") or s.get("data-srcset"), page_url)
        url = absolute(img.get("src"), page_url) or next((absolute(img.get(a), page_url) for a in LAZY_ATTRS if absolute(img.get(a), page_url)), None)
        via = "img"
        if not url and srcset:
            url, via = srcset[-1][0], "srcset"
        if not url:
            index += 1
            continue
        figure = next((a for a in img.iterancestors() if a.tag == "figure"), None)
        caption = normalize_space(figure.xpath("string(.//figcaption)")) if figure is not None else ""
        heading = img.xpath("preceding::*[self::h1 or self::h2 or self::h3][1]")
        link = next((a for a in img.iterancestors() if a.tag == "a"), None)
        types = {(s.get("type") or "").lower() for s in sources if s.get("type")}
        role = (img.get("role") or "").lower()
        alt = img.get("alt")
        out.append({
            "url": url, "page_url": page_url, "alt": alt if alt is None else normalize_space(alt), "title": normalize_space(img.get("title") or "") or None,
            "width": _int(img.get("width")), "height": _int(img.get("height")), "loading": (img.get("loading") or "").lower() or None,
            "lazy_marker": any(img.get(a) for a in LAZY_ATTRS) or "lazyload" in (img.get("class") or "").lower(),
            "source": "picture" if picture is not None and via == "img" else via, "in_picture": picture is not None,
            "picture_formats": sorted({TYPE_FORMAT.get(t, t.split("/")[-1]) for t in types}), "srcset_count": len(srcset),
            "position": index, "decorative": alt == "" and (role in ("presentation", "none") or img.get("aria-hidden") == "true"),
            "caption": caption or None, "heading": normalize_space(heading[0].text_content())[:120] if heading else None,
            "link_text": normalize_space(link.text_content())[:80] if link is not None else None,
            "fetchpriority": (img.get("fetchpriority") or "").lower() or None,
        })
        index += 1
    for prop, key in (("og:image", "property"), ("og:image:url", "property"), ("twitter:image", "name"), ("twitter:image:src", "name")):
        for m in tree.xpath(f"//meta[@{key}='{prop}']/@content"):
            if (u := absolute(m, page_url)):
                out.append(_declared(u, page_url, prop))
    for href in tree.xpath("//link[translate(@rel,'IMAGE_SRC','image_src')='image_src']/@href"):
        if (u := absolute(href, page_url)):
            out.append(_declared(u, page_url, "link:image_src"))
    if css_backgrounds:
        for style in tree.xpath("//*[@style]/@style"):
            for m in CSS_BG.finditer(style):
                if (u := absolute(m.group(1), page_url)):
                    out.append(_declared(u, page_url, "css-background"))
    return out


def _declared(url: str, page_url: str, source: str) -> dict[str, Any]:
    return {"url": url, "page_url": page_url, "alt": None, "title": None, "width": None, "height": None, "loading": None, "lazy_marker": False,
            "source": source, "in_picture": False, "picture_formats": [], "srcset_count": 0, "position": None, "decorative": False,
            "caption": None, "heading": None, "link_text": None, "fetchpriority": None}


# ---------------------------------------------------------------- licences
CC_URL = re.compile(r"creativecommons\.org/(licenses|publicdomain)/([a-z\-]+)(?:/(\d(?:\.\d)?))?", re.I)


def cc_name(href: str) -> str | None:
    m = CC_URL.search(href or "")
    if not m:
        return None
    kind, code, version = m.group(1).lower(), m.group(2).lower(), m.group(3)
    if kind == "publicdomain":
        return "CC0" if code == "zero" else "Public domain" if code == "mark" else None
    return normalize_license(code, version)


def page_license(html: str, page_url: str) -> dict[str, Any]:
    """The licence the page itself states (never inferred): {license, license_url, scope, open_license, stated_by}.
    `scope` is "page" for a licence link anywhere on the page. Images inside a <figure> that carries its own licence link
    get scope "image" from `figure_license`."""
    tree = parse_html(html or "")
    # A licence link inside a <figure> belongs to that figure's image (see figure_licenses), not to the whole page.
    hrefs = [(a.get("href") or "", "rel=license link") for a in tree.xpath("//a[@href][not(ancestor::figure)][contains(concat(' ', normalize-space(@rel), ' '), ' license ')]")]
    hrefs += [(h, "rel=license link") for h in tree.xpath("//link[contains(concat(' ', normalize-space(@rel), ' '), ' license ')]/@href")]
    hrefs += [(h, "Creative Commons link") for h in tree.xpath("//a[not(ancestor::figure)]/@href[contains(.,'creativecommons.org/')]")]
    for href, how in hrefs:
        name = cc_name(href)
        if name:
            url = urljoin(page_url, href)
            return {"license": name, "license_url": url, "scope": "page", "open_license": is_open(name), "stated_by": how}
    for href, _how in hrefs:
        if href.strip():
            return {"license": None, "license_url": urljoin(page_url, href), "scope": "page", "open_license": False,
                    "stated_by": "rel=license link (not a Creative Commons licence)"}
    return {"license": None, "license_url": None, "scope": None, "open_license": False, "stated_by": None}


def figure_licenses(html: str, page_url: str) -> dict[str, dict[str, Any]]:
    """{absolute image url: licence} for images inside a <figure> that has its own Creative Commons / rel=license link."""
    tree = parse_html(html or "")
    out: dict[str, dict[str, Any]] = {}
    for fig in tree.iter("figure"):
        found = None
        for a in fig.xpath(".//a[@href]"):
            name = cc_name(a.get("href") or "")
            if name:
                found = {"license": name, "license_url": urljoin(page_url, a.get("href")), "scope": "image", "open_license": is_open(name),
                         "stated_by": "licence link in the figure"}
                break
        if found:
            for img in fig.iter("img"):
                if (u := absolute(img.get("src"), page_url)):
                    out[u] = found
    return out


def is_own(url: str, own_hosts: set[str]) -> bool:
    h = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    return any(h == o or h.endswith("." + o) for o in own_hosts if o)


# ---------------------------------------------------------------- SEO rules
def alt_problem(alt: str, url: str) -> str | None:
    t = alt.strip()
    low = t.lower()
    stem = filename(url).rsplit(".", 1)[0].lower()
    if FILENAME_ALT.match(t) or CAMERA_NAME.match(low) or (stem and len(stem) > 3 and low.replace(" ", "-") == stem.replace("_", "-")):
        return "looks like a file name"
    if low in GENERIC_ALT:
        return f"is generic ('{t}')"
    if len(t) < 4:
        return "is too short to describe the image"
    return None


def stuffed(alt: str) -> bool:
    words = [w for w in re.findall(r"[a-z0-9]{3,}", alt.lower()) if w not in STOP]
    if any(n >= 3 for n in _counts(words).values()):
        return True
    parts = [p for p in re.split(r"[,;|]", alt) if p.strip()]
    return len(parts) >= 4 and len(alt.split()) >= 8 and all(len(p.split()) <= 3 for p in parts)


def _counts(words: list[str]) -> dict[str, int]:
    c: dict[str, int] = {}
    for w in words:
        c[w] = c.get(w, 0) + 1
    return c


def bad_filename(url: str) -> bool:
    stem = filename(url).rsplit(".", 1)[0]
    return bool(stem) and bool(CAMERA_NAME.match(stem.lower()) or HASHY_NAME.match(stem))


def audit_image(occ: dict[str, Any], probe: dict[str, Any] | None, *, max_bytes: int = 200_000, above_fold: int = 2,
                max_alt: int = 125) -> list[dict[str, str]]:
    """Issues for one image occurrence: [{check, severity, detail, fix}]. `probe` is the image.probe result or None when the
    size was not measured (the rules that need it are then skipped, never guessed)."""
    issues: list[dict[str, str]] = []

    def add(check: str, severity: str, detail: str, fix: str) -> None:
        issues.append({"check": check, "severity": severity, "detail": detail, "fix": fix})

    url, alt, pos = occ["url"], occ.get("alt"), occ.get("position")
    if probe and probe.get("status") and int(probe["status"]) >= 400:
        add("broken_image", "critical", f"The image returns HTTP {probe['status']}", "Fix the image URL or remove the <img> from the page")
        return issues
    if occ["source"] not in ("img", "srcset", "picture"):
        pass  # declared images (og:image, ...) have no alt/size attributes to judge
    else:
        if alt is None and not occ.get("decorative"):
            add("missing_alt", "major", "The <img> has no alt attribute", "Add alt text that describes the image (or alt=\"\" with role=\"presentation\" if it is decorative)")
        elif alt == "" and not occ.get("decorative"):
            add("empty_alt", "minor", "Empty alt text without a decorative marker", "Describe the image, or add role=\"presentation\" if it is purely decorative")
        elif alt:
            why = alt_problem(alt, url)
            if why:
                add("poor_alt", "major", f"The alt text {why}: \"{alt[:80]}\"", "Replace it with a short description of what the image shows")
            if len(alt) > max_alt:
                add("alt_too_long", "minor", f"The alt text is {len(alt)} characters (limit {max_alt})", f"Shorten it to {max_alt} characters or fewer")
            if stuffed(alt):
                add("alt_keyword_stuffing", "major", f"The alt text repeats keywords: \"{alt[:80]}\"", "Write one natural sentence describing the image")
        if not (occ.get("width") and occ.get("height")):
            top = pos is not None and pos < above_fold
            add("missing_dimensions", "major" if top else "minor", "width and/or height attributes are missing (layout shift)",
                "Add the intrinsic width and height attributes (or an aspect-ratio in CSS)")
        lazy = occ.get("loading") == "lazy" or bool(occ.get("lazy_marker"))
        if pos is not None and pos >= above_fold and not lazy:
            add("not_lazy_loaded", "minor", f"Image #{pos + 1} on the page is loaded eagerly", "Add loading=\"lazy\" to images below the fold")
        if pos is not None and pos < above_fold and occ.get("loading") == "lazy":
            add("lazy_above_fold", "major" if pos == 0 else "minor", "An image at the top of the page is lazy-loaded (slower largest paint)",
                "Remove loading=\"lazy\" from the first image and add fetchpriority=\"high\"")
    fmt = file_format(url, (probe or {}).get("content_type"))
    if fmt in LEGACY and not (set(occ.get("picture_formats") or []) & MODERN) and occ["source"] in ("img", "srcset", "picture", "css-background"):
        add("legacy_format", "minor", f"Served as {fmt.upper()}", "Serve WebP or AVIF (keep the original as a fallback in <picture>)")
    size = (probe or {}).get("bytes")
    if isinstance(size, int) and size > max_bytes:
        add("oversized", "major" if size >= 2 * max_bytes else "minor", f"{size // 1024} KB (limit {max_bytes // 1024} KB)",
            "Resize to the displayed size and compress (WebP/AVIF at quality 75-80)")
    if bad_filename(url):
        add("generic_filename", "minor", f"The file name '{filename(url)}' says nothing about the picture",
            "Rename it to describe the picture, for example red-running-shoes.webp")
    return issues


def worst(issues: list[dict[str, str]]) -> str:
    return min((i["severity"] for i in issues), key=lambda s: SEVERITY_ORDER[s], default="ok")
