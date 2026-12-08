"""Pre-publish checklist (deterministic). The same item always gets the same checks, in the same order, with the
same result; the quality gate, the blog writer and the claim verifier all use these rules.

    evidence_corpus(item)          every text an article may take facts from (evidence, local data, sources)
    untraced_numbers(text, corpus) numbers in `text` that do not appear in the corpus
    run_checklist(item, ...)       the full pre-publish checklist as [{key, ok, detail}]
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from aentazo.services.text import numbers_in, word_count

# Template residue and filler that must never reach a published page.
PLACEHOLDER_RE = re.compile(
    r"\{\{[^}]*\}\}|\{(?:city|course|keyword|modifier|name|brand|year)\}|\[(?:city|course|keyword|insert[^\]]*|todo[^\]]*)\]"
    r"|\bTODO\b|\bTBD\b|\bFIXME\b|lorem ipsum|\blorem\b|\bXXX\b|\byour city\b|\bcity name\b|\bplaceholder\b",
    re.IGNORECASE,
)
MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
SMALL_WORDS = frozenset("a an and as at but by for from in into near nor of on or per the to vs via with".split())
ACRONYMS = {
    "mba": "MBA", "bca": "BCA", "mca": "MCA", "bba": "BBA", "mbbs": "MBBS", "bds": "BDS", "btech": "BTech", "mtech": "MTech",
    "b.tech": "B.Tech", "m.tech": "M.Tech", "bcom": "BCom", "mcom": "MCom", "bsc": "BSc", "msc": "MSc", "llb": "LLB", "nirf": "NIRF",
    "jee": "JEE", "neet": "NEET", "gate": "GATE", "cuet": "CUET", "iit": "IIT", "nit": "NIT", "iiit": "IIIT", "ug": "UG", "pg": "PG",
    "lpa": "LPA", "seo": "SEO", "ai": "AI", "ncr": "NCR", "aicte": "AICTE", "ugc": "UGC", "naac": "NAAC",
}
PENALTY = {
    "h1": 15, "keyword_in_h1": 10, "keyword_in_intro": 10, "no_stuffing": 10, "word_count": 15, "numbers_traced": 30,
    "images": 10, "seo_title": 5, "seo_meta": 5, "seo_slug": 5, "seo_canonical": 5, "seo_og": 5, "seo_jsonld": 5,
    "no_placeholders": 30, "banned_phrases": 15, "not_duplicate": 40, "rubric": 20,
}
# Failures a human override can never waive: invented numbers, template residue and duplicates.
HARD_CHECKS = frozenset({"numbers_traced", "no_placeholders", "not_duplicate"})


def headline_case(text: str) -> str:
    """'best btech colleges in pune' → 'Best BTech Colleges in Pune' (acronyms kept, small words lower-case)."""
    out = []
    for i, w in enumerate((text or "").split()):
        low = w.lower()
        if low in ACRONYMS:
            out.append(ACRONYMS[low])
        elif i > 0 and low in SMALL_WORDS:
            out.append(low)
        elif w[:1].isalpha():
            out.append(w[:1].upper() + w[1:] if not w.isupper() else w)
        else:
            out.append(w)
    return " ".join(out)


def plain(markdown: str) -> str:
    """Markdown → plain text (images dropped, links → their text, markup removed)."""
    t = MD_IMAGE_RE.sub(" ", markdown or "")
    t = MD_LINK_RE.sub(r"\1", t)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"[*_`>|]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def h1_of(markdown: str) -> str | None:
    m = re.search(r"^#\s+(.+?)\s*$", markdown or "", re.M)
    return m.group(1).strip() if m else None


def body_without_h1(markdown: str) -> str:
    return re.sub(r"^#\s+.+?$", "", markdown or "", count=1, flags=re.M)


def first_words(markdown: str, n: int = 100) -> str:
    return " ".join(plain(body_without_h1(markdown)).split()[:n])


def contains_keyword(text: str, keyword: str) -> bool:
    """All content words of the keyword appear in `text` (order-free, case-insensitive): 'btech colleges pune'
    matches 'BTech colleges in Pune'."""
    if not keyword:
        return True
    toks = [t for t in re.findall(r"[a-z0-9.]+", keyword.lower()) if t not in SMALL_WORDS]
    hay = " " + re.sub(r"[^a-z0-9.]+", " ", (text or "").lower()) + " "
    return all(f" {t} " in hay for t in toks)


def keyword_count(text: str, keyword: str) -> int:
    if not keyword:
        return 0
    return len(re.findall(rf"(?<![a-z0-9]){re.escape(keyword.lower())}(?![a-z0-9])", (text or "").lower()))


def is_stuffed(markdown: str, keyword: str) -> bool:
    """More than one exact use per 120 words (minimum allowance 3), or more than twice in one paragraph."""
    if not keyword:
        return False
    text = plain(markdown)
    allowed = max(3, word_count(text) // 120)
    if keyword_count(text, keyword) > allowed:
        return True
    return any(keyword_count(p, keyword) > 2 for p in re.split(r"\n\s*\n", markdown or ""))


def placeholders(text: str) -> list[str]:
    return sorted({m.group(0) for m in PLACEHOLDER_RE.finditer(text or "")})


# ---------------------------------------------------------------- evidence + numbers
def _indian(n: int) -> str:
    s = str(abs(n))
    if len(s) <= 3:
        return ("-" if n < 0 else "") + s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ("-" if n < 0 else "") + ",".join(groups) + "," + tail


def number_variants(value: Any) -> list[str]:
    """How a number from a dataset may be written in prose: 250000, 250,000, 2,50,000, 91, 91%, 8.5."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return []
    v = float(value)
    out = []
    if v.is_integer():
        i = int(v)
        out += [str(i), f"{i:,}", _indian(i), f"{i}%"]
    else:
        out += [f"{v:g}", f"{v:.1f}", f"{v:.2f}", f"{v:g}%"]
    return list(dict.fromkeys(out))


def _flatten(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, dict):
        return [s for v in value.values() for s in _flatten(v)]
    if isinstance(value, list | tuple):
        return [s for v in value for s in _flatten(v)]
    if isinstance(value, int | float) and not isinstance(value, bool):
        return number_variants(value)
    return [str(value)]


def evidence_corpus(item: Any) -> str:
    """Everything the article may take a fact from: evidence lines, the local dataset record (numbers in every
    common written form), source texts, and the item's own source text."""
    data = getattr(item, "data", {}) or {}
    parts: list[str] = []
    for e in data.get("evidence") or []:
        if isinstance(e, dict):
            parts.append(str(e.get("text") or ""))
            parts += [str(n) for n in e.get("numbers") or []]
        elif isinstance(e, str):
            parts.append(e)
    parts += _flatten(data.get("local_data") or {})
    for s in data.get("sources") or []:
        if isinstance(s, dict):
            parts += [str(s.get("title") or ""), str(s.get("text") or "")]
    parts += [getattr(item, "text", "") or "", getattr(item, "summary", "") or ""]
    return "\n".join(p for p in parts if p)


def _digits(n: str) -> str:
    return re.sub(r"\D", "", n)


@dataclass
class NumberIndex:
    numbers: set[str]
    digits: set[str]

    @classmethod
    def of(cls, corpus: str) -> NumberIndex:
        nums = numbers_in(corpus, significant_only=False)
        return cls(numbers=nums, digits={_digits(n) for n in nums if _digits(n)})

    def traced(self, number: str) -> bool:
        return number in self.numbers or (_digits(number) != "" and _digits(number) in self.digits)


def untraced_numbers(text: str, corpus: str | NumberIndex) -> list[str]:
    index = corpus if isinstance(corpus, NumberIndex) else NumberIndex.of(corpus)
    # Image credits ("CC BY-SA 4.0", file names) are not claims: only the article's own words are checked.
    return sorted(n for n in numbers_in(MD_IMAGE_RE.sub(" ", text or "")) if not index.traced(n))


# ---------------------------------------------------------------- the checklist
def _check(key: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"key": key, "ok": bool(ok), "detail": detail}


def run_checklist(
    item: Any,
    *,
    min_words: int,
    max_words: int,
    banned: list[str] | None = None,
    require_images: bool = True,
    check_seo_block: bool = True,
) -> list[dict[str, Any]]:
    """The pre-publish checklist (docs: SEO §6.4). Order and wording are stable so verdicts are reproducible."""
    from aentazo.services import banned as banned_mod
    from aentazo.services.seo_rules import META_MAX, META_MIN, TITLE_MAX, TITLE_MIN
    from aentazo.services.slug import validate_slug

    data = item.data or {}
    md = item.formats.get("article") or item.formats.get("blog_post") or item.main_body()
    keyword = str(data.get("keyword") or "").strip()
    h1 = h1_of(md) or (item.title if md and not md.lstrip().startswith("#") else None)
    text = plain(md)
    words = word_count(text)
    checks: list[dict[str, Any]] = []

    checks.append(_check("h1", bool(h1), f"H1: {h1[:80]}" if h1 else "No H1 heading"))
    checks.append(_check("keyword_in_h1", bool(h1) and contains_keyword(h1 or "", keyword),
                         f"'{keyword}' in the H1" if keyword else "No target keyword set"))
    checks.append(_check("keyword_in_intro", contains_keyword(first_words(md, 100), keyword),
                         f"'{keyword}' within the first 100 words" if keyword else "No target keyword set"))
    checks.append(_check("no_stuffing", not is_stuffed(md, keyword), f"'{keyword}' used {keyword_count(text, keyword)} time(s) in {words} words"))
    checks.append(_check("word_count", min_words <= words <= max_words, f"{words} words (range {min_words}–{max_words})"))

    claims = data.get("claims") if isinstance(data.get("claims"), dict) else None
    untraced = list(claims.get("untraced") or []) if claims is not None else untraced_numbers(md, evidence_corpus(item))
    checks.append(_check("numbers_traced", not untraced,
                         "Every number traces to the evidence" if not untraced else "Numbers not in the evidence: " + ", ".join(untraced[:8])))

    images = [i for i in data.get("images") or [] if isinstance(i, dict)]
    good = [i for i in images if i.get("slot") and str(i.get("alt") or "").strip() and (i.get("license") or i.get("credit"))]
    no_image = [n for n in data.get("no_image") or [] if isinstance(n, dict) and n.get("reason")]
    if good:
        checks.append(_check("images", True, f"{len(good)} image(s) in declared slots with alt text and licence/credit"))
    elif require_images:
        checks.append(_check("images", False, "No image with a slot, alt text and licence/credit"
                             + (f" ({no_image[0]['reason']})" if no_image else "")))
    else:
        checks.append(_check("images", True, "Images optional for this workspace" + (f"; {no_image[0]['reason']}" if no_image else "")))

    if check_seo_block:
        seo = data.get("seo") if isinstance(data.get("seo"), dict) else {}
        title, meta, slug = str(seo.get("title_tag") or ""), str(seo.get("meta_description") or ""), str(seo.get("slug") or "")
        og = seo.get("og") if isinstance(seo.get("og"), dict) else {}
        canonical = str(seo.get("canonical_url") or "")
        jsonld = seo.get("json_ld")
        checks.append(_check("seo_title", TITLE_MIN <= len(title) <= TITLE_MAX, f"Title tag {len(title)} chars ({TITLE_MIN}–{TITLE_MAX})"))
        checks.append(_check("seo_meta", META_MIN <= len(meta) <= META_MAX, f"Meta description {len(meta)} chars ({META_MIN}–{META_MAX})"))
        slug_issues = validate_slug(slug) if slug else ["Slug is empty"]
        checks.append(_check("seo_slug", not slug_issues, "Slug ok" if not slug_issues else "; ".join(slug_issues)))
        checks.append(_check("seo_canonical", canonical.startswith(("http://", "https://")), f"Canonical: {canonical or 'missing'}"))
        og_ok = all(og.get(k) for k in ("title", "description", "url"))
        checks.append(_check("seo_og", og_ok, "Open Graph title/description/url present" if og_ok else "Open Graph tags incomplete"))
        jsonld_ok = bool(jsonld) and (isinstance(jsonld, list | dict))
        checks.append(_check("seo_jsonld", jsonld_ok, "JSON-LD present" if jsonld_ok else "No JSON-LD"))

    found = placeholders(f"{item.title}\n{md}")
    checks.append(_check("no_placeholders", not found, "No template residue" if not found else "Found: " + ", ".join(found[:6])))
    hits = banned_mod.scan(f"{item.title}\n{md}", banned_mod.banned_phrases(banned or []))
    checks.append(_check("banned_phrases", not hits, "No banned phrases" if not hits else "Banned: " + ", ".join(h["phrase"] for h in hits[:6])))

    dup = data.get("duplicate") if isinstance(data.get("duplicate"), dict) else None
    if dup is None:
        checks.append(_check("not_duplicate", True, "Duplicate check did not run for this item"))
    else:
        of = dup.get("of") or {}
        checks.append(_check("not_duplicate", not dup.get("is_duplicate"),
                             "Not a duplicate" if not dup.get("is_duplicate")
                             else f"Duplicates '{(of.get('title') if isinstance(of, dict) else of) or 'existing content'}' "
                                  f"({float(dup.get('similarity') or 0):.0%} overlap)"))
    return checks


def score(checks: list[dict[str, Any]]) -> int:
    return max(0, 100 - sum(PENALTY.get(c["key"], 10) for c in checks if not c["ok"]))
