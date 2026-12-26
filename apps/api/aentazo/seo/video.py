"""Short branded video (deterministic, local): a vertical 1080x1920 MP4 built from the article's own words and pictures
on the client's brand template. No cloud service and no model: Pillow draws the frames, FFmpeg encodes them.

    title card      the article title on the brand template (seo/brandimage.py: brand colours, heading font, logo)
    key points      one card per section heading of the article (up to 4), same template
    pictures        the article's own images (the client's site photos / branded pictures), on a brand-coloured canvas
    end card        the brand name (or the site's domain)

Nothing is invented: every word comes from the article or the brand kit, every picture from the article. When FFmpeg
is not installed, `ffmpeg_path()` is None and the caller reports the step as skipped with that reason."""

from __future__ import annotations

import asyncio
import io
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from aentazo.seo.brandimage import FALLBACK_PRIMARY, render

WIDTH, HEIGHT = 1080, 1920
MAX_POINTS = 4
MAX_PICTURES = 3
FFMPEG_TIMEOUT_S = 180


class VideoError(Exception):
    """The video could not be made (FFmpeg missing or failed); the message says why in plain words."""


def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


def _rgb(h: str | None) -> tuple[int, int, int]:
    v = (h or FALLBACK_PRIMARY).lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    try:
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    except ValueError:
        return _rgb(FALLBACK_PRIMARY)


def _canvas(primary: str | None) -> Any:
    from PIL import Image

    r, g, b = _rgb(primary)
    return Image.new("RGB", (WIDTH, HEIGHT), (max(0, r - 40), max(0, g - 40), max(0, b - 40)))


def _place(card_png: bytes, primary: str | None) -> bytes:
    """Put a landscape card (1200x630) or a picture in the middle of a vertical brand-coloured frame."""
    from PIL import Image

    frame = _canvas(primary)
    img = Image.open(io.BytesIO(card_png)).convert("RGB")
    scale = min(WIDTH / img.width, (HEIGHT * 0.62) / img.height)
    img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
    frame.paste(img, ((WIDTH - img.width) // 2, (HEIGHT - img.height) // 2))
    out = io.BytesIO()
    frame.save(out, format="PNG")
    return out.getvalue()


def frames(*, title: str, points: list[str], pictures: list[bytes], brand_kit: dict[str, Any] | None, domain: str,
           heading_font: bytes | None = None, logo: bytes | None = None) -> list[bytes]:
    """The PNG frames of the video, in order. `pictures` are image bytes already downloaded by the caller."""
    kit = brand_kit or {}
    colors = kit.get("colors") or {}
    primary, secondary = colors.get("primary"), colors.get("secondary")
    brand = str(kit.get("name") or "")

    def card(text: str, eyebrow: str) -> bytes:
        png = render(title=text[:140], eyebrow=eyebrow[:60], brand=brand, domain=domain, primary=primary, secondary=secondary,
                     heading_font=heading_font, body_font=heading_font, logo=logo)
        return _place(png, primary)

    out = [card(title, brand or domain)]
    for p in [p for p in points if p.strip()][:MAX_POINTS]:
        out.append(card(p, title))
    for pic in pictures[:MAX_PICTURES]:
        try:
            out.append(_place(pic, primary))
        except Exception:  # noqa: BLE001 - a broken picture is left out, never replaced by something else
            continue
    out.append(card(brand or domain or title, domain if brand else ""))
    return out


def _encode(ffmpeg: str, folder: Path, count: int, seconds: float) -> bytes:
    listing = folder / "frames.txt"
    lines = []
    for i in range(count):
        lines += [f"file 'f{i:02d}.png'", f"duration {seconds:.2f}"]
    lines.append(f"file 'f{count - 1:02d}.png'")  # the concat demuxer needs the last frame again for its duration
    listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
    target = folder / "out.mp4"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
           "-vf", f"fps=30,scale={WIDTH}:{HEIGHT},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
           "-movflags", "+faststart", "-an", str(target)]
    res = subprocess.run(cmd, capture_output=True, timeout=FFMPEG_TIMEOUT_S, check=False)  # noqa: S603 - fixed argv, no shell
    if res.returncode != 0 or not target.is_file():
        raise VideoError("FFmpeg could not encode the video: " + res.stderr.decode("utf-8", "replace").strip()[:300])
    return target.read_bytes()


async def encode(frame_pngs: list[bytes], *, seconds_per_frame: float = 2.5) -> bytes:
    """MP4 (H.264, yuv420p, no audio) from the frames. Raises VideoError when FFmpeg is missing or fails."""
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        raise VideoError("FFmpeg is not installed on the server, so no video was made (install the ffmpeg package)")
    if not frame_pngs:
        raise VideoError("Nothing to put in the video")
    with tempfile.TemporaryDirectory(prefix="aentazo-video-") as tmp:
        folder = Path(tmp)
        for i, png in enumerate(frame_pngs):
            (folder / f"f{i:02d}.png").write_bytes(png)
        return await asyncio.to_thread(_encode, ffmpeg, folder, len(frame_pngs), seconds_per_frame)
