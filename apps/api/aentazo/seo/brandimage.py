"""Branded image template (Pillow, deterministic): the picture used when neither the client's own site nor an openly
licensed photo fits a slot. Same layout every time, so every article of a client looks like part of one brand:

    ┌──────────────────────────────────────────────┐
    │ EYEBROW (section / brand)            ◯  ◯    │  primary → secondary gradient, soft brand shapes on the right
    │ Title of the article or section,             │  heading font of the brand (Google Font when it can be loaded)
    │ wrapped on up to 3 lines                     │  text colour chosen for contrast on the brand colour
    │                                              │
    │ [logo] Brand name                 domain.com │  footer band
    └──────────────────────────────────────────────┘

No text is invented: the title, eyebrow, brand name and domain are given by the caller."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from aentazo.seo.brand import luminance, readable_on

SIZE = (1200, 630)
FALLBACK_PRIMARY = "#1f2937"
SYSTEM_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "C:/Windows/Fonts/arialbd.ttf",
)
SYSTEM_FONTS_REGULAR = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "C:/Windows/Fonts/arial.ttf",
)


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))  # type: ignore[return-value]


def _shade(h: str, amount: float) -> str:
    r, g, b = _rgb(h)
    target = (0, 0, 0) if amount < 0 else (255, 255, 255)
    m = _mix((r, g, b), target, abs(amount))
    return "#%02x%02x%02x" % m


def _font(data: bytes | None, size: int, bold: bool = True) -> Any:
    from PIL import ImageFont

    if data:
        try:
            return ImageFont.truetype(io.BytesIO(data), size)
        except OSError:
            pass
    for path in SYSTEM_FONTS if bold else SYSTEM_FONTS_REGULAR:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _wrap(draw: Any, text: str, font: Any, width: int, max_lines: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = w
        if len(lines) == max_lines:
            break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and " ".join(lines) != " ".join(words):
        last = lines[-1]
        while last and draw.textlength(last + "…", font=font) > width:
            last = last[:-1]
        lines[-1] = last.rstrip() + "…"
    return lines


def render(*, title: str, eyebrow: str = "", brand: str = "", domain: str = "", primary: str | None = None,
           secondary: str | None = None, heading_font: bytes | None = None, body_font: bytes | None = None,
           logo: bytes | None = None, size: tuple[int, int] = SIZE) -> bytes:
    """PNG bytes of the brand template."""
    from PIL import Image, ImageDraw

    w, h = size
    p = primary or FALLBACK_PRIMARY
    s = secondary or _shade(p, -0.35 if luminance(p) > 0.25 else 0.25)
    pa, sa = _rgb(p), _rgb(s)
    img = Image.new("RGB", size, pa)
    px = img.load()
    for y in range(h):
        for x in range(0, w, 4):  # diagonal gradient, 4px columns are invisible at this size and 4× faster
            c = _mix(pa, sa, min(1.0, (x / w) * 0.65 + (y / h) * 0.35))
            for dx in range(4):
                if x + dx < w:
                    px[x + dx, y] = c
    draw = ImageDraw.Draw(img, "RGBA")
    ink = readable_on(p)
    ink_rgb = _rgb(ink)
    soft = (*ink_rgb, 22)
    draw.ellipse((w - 420, -160, w + 160, 420), fill=soft)
    draw.ellipse((w - 260, h - 300, w + 80, h + 40), fill=(*ink_rgb, 16))
    draw.rounded_rectangle((w - 330, 120, w - 150, 300), radius=36, outline=(*ink_rgb, 60), width=4)

    pad = 72
    text_w = w - pad * 2 - 220
    y = pad
    if eyebrow:
        f_eye = _font(body_font or heading_font, 26, bold=True)
        draw.text((pad, y), eyebrow.upper()[:60], font=f_eye, fill=(*ink_rgb, 210))
        y += 52
    size_title = 66
    f_title = _font(heading_font, size_title)
    lines = _wrap(draw, title.strip(), f_title, text_w, 3)
    while len(lines) == 3 and size_title > 46 and lines[-1].endswith("…"):
        size_title -= 6
        f_title = _font(heading_font, size_title)
        lines = _wrap(draw, title.strip(), f_title, text_w, 3)
    for ln in lines:
        draw.text((pad, y), ln, font=f_title, fill=ink)
        y += int(size_title * 1.18)

    band_top = h - 110
    draw.rectangle((0, band_top, w, h), fill=(*_rgb(_shade(p, -0.25)), 235) if ink == "#ffffff" else (255, 255, 255, 200))
    band_ink = "#ffffff" if ink == "#ffffff" else "#111111"
    x = pad
    if logo:
        try:
            with Image.open(io.BytesIO(logo)) as lg:
                lg = lg.convert("RGBA")
                ratio = 56 / max(1, lg.height)
                lg = lg.resize((max(1, min(220, int(lg.width * ratio))), 56))
                img.paste(lg, (x, band_top + 27), lg)
                x += lg.width + 18
        except Exception:  # an unreadable logo never blocks the picture
            pass
    f_band = _font(heading_font, 30)
    if brand:
        draw.text((x, band_top + 36), brand[:40], font=f_band, fill=band_ink)
    if domain:
        f_dom = _font(body_font, 24, bold=False)
        tw = draw.textlength(domain, font=f_dom)
        draw.text((w - pad - tw, band_top + 42), domain, font=f_dom, fill=band_ink)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def google_font_css_url(family: str, weight: int = 700) -> str:
    from urllib.parse import quote_plus

    return f"https://fonts.googleapis.com/css2?family={quote_plus(family)}:wght@{weight}&display=swap"


def font_file_url(css: str) -> str | None:
    """The first TrueType / OpenType file of a Google Fonts stylesheet (requested with an old browser user agent)."""
    import re

    m = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+\.(?:ttf|otf))\)", css or "")
    return m.group(1) if m else None
