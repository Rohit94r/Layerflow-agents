"""Next.js (App Router) metadata patches. The SEO block becomes a typed `export const metadata` object:

    export const metadata: Metadata = {
      title: "...", description: "...",
      alternates: { canonical: "..." },
      openGraph: { title: "...", description: "...", url: "...", type: "article", images: ["..."] },
    };

`patch_page_source()` replaces an existing `export const metadata = {...}` object (balanced-brace scan that skips
strings and comments) or inserts one before the default export. Files that compute metadata in a
`generateMetadata()` function are never rewritten: those get a suggested snippet for a developer instead."""

from __future__ import annotations

import json
import re
from typing import Any

METADATA_RE = re.compile(r"export\s+const\s+metadata\b")
GENERATE_RE = re.compile(r"export\s+(?:async\s+)?function\s+generateMetadata\b")
DEFAULT_EXPORT_RE = re.compile(r"^export\s+default\b", re.M)
IMPORT_TYPE = 'import type { Metadata } from "next";'


def js(value: str) -> str:
    return json.dumps(value or "", ensure_ascii=False)


def metadata_block(seo: dict[str, Any]) -> str:
    og = seo.get("og") if isinstance(seo.get("og"), dict) else {}
    lines = [
        "export const metadata: Metadata = {",
        f"  title: {js(str(seo.get('title_tag') or ''))},",
        f"  description: {js(str(seo.get('meta_description') or ''))},",
    ]
    if seo.get("canonical_url"):
        lines.append(f"  alternates: {{ canonical: {js(str(seo['canonical_url']))} }},")
    og_lines = [f"    title: {js(str(og.get('title') or seo.get('title_tag') or ''))},",
                f"    description: {js(str(og.get('description') or seo.get('meta_description') or ''))},"]
    if og.get("url"):
        og_lines.append(f"    url: {js(str(og['url']))},")
    og_lines.append(f"    type: {js(str(og.get('type') or 'article'))},")
    if og.get("image"):
        og_lines.append(f"    images: [{js(str(og['image']))}],")
    lines += ["  openGraph: {", *og_lines, "  },", "};"]
    return "\n".join(lines)


def _object_end(src: str, start: int) -> int | None:
    """Index just past the `}` that closes the object literal opening at `start` (a `{`), skipping strings,
    template literals and comments. None when unbalanced."""
    depth, i, n = 0, start, len(src)
    while i < n:
        ch = src[i]
        if ch in "\"'`":
            quote = ch
            i += 1
            while i < n and src[i] != quote:
                i += 2 if src[i] == "\\" else 1
        elif src.startswith("//", i):
            nl = src.find("\n", i)
            i = n if nl < 0 else nl
        elif src.startswith("/*", i):
            end = src.find("*/", i + 2)
            i = n if end < 0 else end + 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return None


def uses_generate_metadata(src: str) -> bool:
    return bool(GENERATE_RE.search(src or ""))


def metadata_only_change(before: str, after: str) -> bool:
    """True when the two sources differ only inside an existing `export const metadata = {...}` object: everything before
    and after that object is identical. Adding a new block is never "metadata only"; the only allowed change outside the object is the type-only `Metadata` import."""
    spans = []
    for src in (before, after):
        m = METADATA_RE.search(src)
        brace = src.find("{", m.end()) if m else -1
        end = _object_end(src, brace) if brace >= 0 else None
        if m is None or end is None:
            return False
        spans.append((m.start(), end))
    (b0, b1), (a0, a1) = spans
    head_before, head_after = before[:b0], after[:a0]
    # The one allowed change outside the object: the type-only `Metadata` import the new block needs.
    if IMPORT_TYPE not in head_before and IMPORT_TYPE + "\n" in head_after:
        head_after = head_after.replace(IMPORT_TYPE + "\n", "", 1)
    return head_before == head_after and before[b1:] == after[a1:]


def patch_page_source(src: str, seo: dict[str, Any]) -> str | None:
    """New file content, or None when the file must be changed by a developer (generateMetadata, unbalanced)."""
    if uses_generate_metadata(src):
        return None
    block = metadata_block(seo)
    m = METADATA_RE.search(src)
    if m:
        brace = src.find("{", m.end())
        if brace < 0:
            return None
        end = _object_end(src, brace)
        if end is None:
            return None
        if end < len(src) and src[end] == ";":
            end += 1
        out = src[: m.start()] + block + src[end:]
    else:
        d = DEFAULT_EXPORT_RE.search(src)
        insert_at = d.start() if d else len(src)
        sep = "" if insert_at == 0 or src[:insert_at].endswith("\n\n") else ("\n" if src[:insert_at].endswith("\n") else "\n\n")
        out = src[:insert_at] + sep + block + "\n\n" + src[insert_at:]
    if not re.search(r"import\s+(?:type\s+)?\{[^}]*\bMetadata\b[^}]*\}\s*from\s*['\"]next['\"]", out):
        # Imports may come in any order in TypeScript: the type import goes first (after a directive, if any),
        # which never splits a multi-line import statement.
        directive = re.match(r"\s*(['\"])use (?:client|server)\1;?[^\n]*\n", out)
        at = directive.end() if directive else 0
        out = out[:at] + IMPORT_TYPE + "\n" + out[at:]
    return out


def page_path(pattern: str, *, slug: str, canonical: str | None) -> str:
    """`app/blog/{slug}/page.tsx` with {slug} and {path} (the canonical URL path without slashes at the ends)."""
    from urllib.parse import urlsplit

    path = urlsplit(canonical).path.strip("/") if canonical else slug
    return (pattern or "app/{slug}/page.tsx").replace("{slug}", slug).replace("{path}", path).lstrip("/")
