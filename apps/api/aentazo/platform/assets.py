"""Files the client uploads at onboarding (Assets & Templates step).

    image_template   JPG / PNG / WebP up to 5 MB. Served by id at /api/public/v1/assets/<id> so the image agent can
                     place it in a blog (it joins the client's own picture library, matched by its file name words)
    blog_template    DOC(X) / PDF / HTML / TXT / MD up to 5 MB. Its text and heading outline are kept and shown to the
                     writers as a style sample (structure and voice to follow, never text to copy)

At most MAX_PER_KIND files of each kind per workspace. Nothing here calls the network."""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any
from urllib.parse import unquote

from aentazo.services.text import normalize_space, word_count

KINDS = ("image_template", "blog_template")
MAX_PER_KIND = 15
MAX_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
DOC_EXT = {"pdf", "html", "htm", "docx", "txt", "md"}
STYLE_SAMPLE_CHARS = 700
STYLE_SAMPLES = 3


class AssetError(ValueError):
    pass


def _ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def file_words(filename: str) -> list[str]:
    stem = unquote(filename).rsplit(".", 1)[0]
    words = [w for w in re.split(r"[^a-z0-9]+", stem.lower()) if len(w) > 2 and not w.isdigit()]
    return list(dict.fromkeys(w for w in words if w not in {"img", "image", "photo", "pic", "final", "copy", "new", "jpg", "png"}))


def check_image(filename: str, content_type: str, data: bytes) -> tuple[str, int | None, int | None]:
    """The real image type (from its bytes, not the name) and its size; raises AssetError when it is not an image."""
    from PIL import Image, UnidentifiedImageError

    if len(data) > MAX_BYTES:
        raise AssetError(f"{filename} is larger than 5 MB")
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt = (im.format or "").upper()
            width, height = im.size
    except (UnidentifiedImageError, OSError) as exc:
        raise AssetError(f"{filename} is not a JPG, PNG or WebP picture") from exc
    real = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}.get(fmt)
    if real is None:
        raise AssetError(f"{filename} is not a JPG, PNG or WebP picture")
    return real, width, height


def _docx_text(data: bytes) -> tuple[str, list[str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    paras, heads = [], []
    for p in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
        text = normalize_space("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)))
        if not text:
            continue
        paras.append(text)
        if re.search(r'<w:pStyle w:val="(Heading|Title)\d*"', p):
            heads.append(text)
    return "\n".join(paras), heads


def _html_text(data: bytes) -> tuple[str, list[str]]:
    from lxml import html as lh

    tree = lh.fromstring(data.decode("utf-8", "ignore") or "<p></p>")
    for bad in tree.xpath("//script|//style|//nav|//footer|//header"):
        bad.drop_tree()
    heads = [normalize_space(h.text_content()) for h in tree.xpath("//h1|//h2|//h3")]
    blocks = [normalize_space(b.text_content()) for b in tree.xpath("//h1|//h2|//h3|//p|//li")]
    return "\n".join(b for b in blocks if b), [h for h in heads if h]


def _pdf_text(data: bytes) -> tuple[str, list[str]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    text = "\n".join((page.extract_text() or "") for page in reader.pages[:30])
    return text, []


def _plain_text(data: bytes, md: bool) -> tuple[str, list[str]]:
    text = data.decode("utf-8", "ignore")
    heads = [normalize_space(m) for m in re.findall(r"^#{1,3}\s+(.+)$", text, flags=re.M)] if md else []
    return text, heads


def read_document(filename: str, data: bytes) -> tuple[str, dict[str, Any]]:
    """Text and outline of a blog template; raises AssetError for unsupported or unreadable files."""
    if len(data) > MAX_BYTES:
        raise AssetError(f"{filename} is larger than 5 MB")
    ext = _ext(filename)
    if ext not in DOC_EXT:
        raise AssetError(f"{filename}: upload a DOCX, PDF, HTML, TXT or MD file (old .doc files: save as .docx first)")
    try:
        if ext == "docx":
            text, heads = _docx_text(data)
        elif ext in ("html", "htm"):
            text, heads = _html_text(data)
        elif ext == "pdf":
            text, heads = _pdf_text(data)
        else:
            text, heads = _plain_text(data, ext == "md")
    except Exception as exc:  # corrupt zip / pdf / markup
        raise AssetError(f"{filename} could not be read") from exc
    lines = [normalize_space(x) for x in text.splitlines()]
    text = "\n".join(x for x in lines if x)
    if word_count(text) < 30:
        raise AssetError(f"{filename} has almost no text to learn a style from")
    title = heads[0] if heads else (lines[0][:120] if lines else filename)
    meta = {"title": title, "headings": heads[:25], "words": word_count(text)}
    return text[:60_000], meta


# Kinds of workspace asset:
#   image_template / blog_template   uploaded by the client at onboarding
#   brand_logo / site_image          read from the client's own website at onboarding (the brand kit's files)
#   generated_image / generated_video made by a run from the brand kit (linked to the run and the article in `meta`)
UPLOAD_KINDS = ("image_template", "blog_template")
SERVED_KINDS = frozenset({"image_template", "brand_logo", "site_image", "generated_image", "generated_video"})


def asset_out(a: Any, base_url: str) -> dict[str, Any]:
    out = {"id": str(a.id), "kind": a.kind, "filename": a.filename, "content_type": a.content_type, "size": a.size,
           "created_at": a.created_at.isoformat() if a.created_at else None}
    if a.kind in SERVED_KINDS:
        meta = a.meta or {}
        out.update(url=public_url(a.id, base_url), width=a.width, height=a.height,
                   **{k: meta.get(k) for k in ("run_id", "content_id", "title", "source_url", "seconds", "frames") if meta.get(k) is not None})
    else:
        out.update(title=(a.meta or {}).get("title"), words=(a.meta or {}).get("words"), headings=(a.meta or {}).get("headings", [])[:8])
    return out


def public_url(asset_id: Any, base_url: str) -> str:
    return f"{base_url.rstrip('/')}/api/public/v1/assets/{asset_id}"


def library_entries(images: list[Any], base_url: str) -> list[dict[str, Any]]:
    """Uploaded image templates in the shape of seo/brand.py image_library rows (matched by their file name words)."""
    out = []
    for a in images:
        words = file_words(a.filename)
        alt = " ".join(words).capitalize()
        out.append({"url": public_url(a.id, base_url), "alt": alt, "page": None, "caption": "", "heading": "", "file_words": words,
                    "words": words[:30] or ["brand"], "width": a.width, "height": a.height, "uploaded": True})
    return out


def style_samples(docs: list[Any]) -> list[dict[str, Any]]:
    """Short style samples for the writers: title, outline and the opening of each uploaded blog template."""
    out = []
    for a in docs[:STYLE_SAMPLES]:
        meta = a.meta or {}
        opening = a.text[:STYLE_SAMPLE_CHARS].rsplit(" ", 1)[0] if len(a.text) > STYLE_SAMPLE_CHARS else a.text
        out.append({"title": meta.get("title") or a.filename, "headings": (meta.get("headings") or [])[:10], "words": meta.get("words"),
                    "opening": opening})
    return out


async def record_generated(tenant_id: Any, *, kind: str, filename: str, content_type: str, data: bytes, meta: dict[str, Any],
                           width: int | None = None, height: int | None = None) -> Any:
    """Save a file a run made (or read from the client's site) as a workspace asset. The same file name in the same
    workspace is stored once (names carry the content hash), so re-runs do not pile up copies."""
    from sqlalchemy import select

    from aentazo.core.db import session_factory
    from aentazo.models import WorkspaceAsset

    async with session_factory()() as db:
        row = (await db.execute(select(WorkspaceAsset).where(WorkspaceAsset.tenant_id == tenant_id, WorkspaceAsset.kind == kind,
                                                             WorkspaceAsset.filename == filename).limit(1))).scalar_one_or_none()
        if row is None:
            row = WorkspaceAsset(tenant_id=tenant_id, kind=kind, filename=filename, content_type=content_type, size=len(data), width=width,
                                 height=height, data=data, text="", meta=dict(meta))
            db.add(row)
        else:
            row.meta = {**(row.meta or {}), **{k: v for k, v in meta.items() if v is not None}}
        await db.commit()
        await db.refresh(row)
        return row
