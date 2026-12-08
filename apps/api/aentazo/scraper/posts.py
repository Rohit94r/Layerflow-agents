"""Posts of a competitor site: feed discovery, post-like URLs, titles and dates from a page, topic text (pure functions)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from urllib.parse import unquote, urljoin, urlsplit

from aentazo.platform.extract import parse_html
from aentazo.services.text import normalize_space

FEED_PATHS = ("/feed", "/rss.xml", "/feed.xml", "/atom.xml")
POST_HINTS = re.compile(r"/(blog|news|article|articles|post|posts|insights|resources|guides?|stories|story|updates?)/|/20\d\d/", re.I)
GENERIC_LABELS = {"www", "blog", "blogs", "news", "com", "org", "net", "edu", "info", "co", "example"}
SEPARATORS = (" | ", " – ", " — ", " - ", " :: ")


def looks_like_feed(url: str) -> bool:
    path = urlsplit(url).path.lower().rstrip("/")
    return path.endswith((".xml", ".rss", ".atom", "/feed", "/rss", "/atom"))


def feed_links(html: str, base: str) -> list[str]:
    tree = parse_html(html or "")
    out = []
    for el in tree.xpath("//link[@rel='alternate'][@href]"):
        if any(t in (el.get("type") or "").lower() for t in ("rss", "atom")):
            out.append(urljoin(base, el.get("href")))
    return list(dict.fromkeys(out))


def is_post_url(url: str, include: list[str]) -> bool:
    if include:
        return True  # the caller already filtered with the include patterns
    path = urlsplit(url).path
    return path.count("/") >= 2 and bool(POST_HINTS.search(path))


def slug_title(url: str) -> str:
    slug = unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]).rsplit(".", 1)[0]
    return normalize_space(re.sub(r"[-_]+", " ", slug)).capitalize() or url


def page_post(html: str) -> dict[str, str | None]:
    """{title, published_at} as the page states them (og:title / title / h1; article:published_time / JSON-LD / <time>)."""
    tree = parse_html(html or "")

    def first(xp: str) -> str | None:
        found = tree.xpath(xp)
        if not found:
            return None
        v = found[0] if isinstance(found[0], str) else found[0].text_content()
        return normalize_space(v) or None

    title = first("//meta[@property='og:title']/@content") or first("//h1") or first("//title")
    published = first("//meta[@property='article:published_time']/@content") or first("//time[@datetime]/@datetime")
    if not published:
        for script in tree.xpath("//script[@type='application/ld+json']"):
            m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', script.text or "")
            if m:
                published = m.group(1)
                break
    return {"title": title, "published_at": published}


def parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        from dateutil import parser

        d = parser.parse(raw)
    except (ValueError, OverflowError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def clean_topic(title: str, site_host: str) -> str:
    """The title without a trailing " | Brand" (only when the suffix names the competitor), lower-cased, at most 120 characters."""
    t = normalize_space(title)
    names = [x for x in site_host.lower().split(".") if len(x) > 2 and x not in GENERIC_LABELS]
    for sep in SEPARATORS:
        head, _, tail = t.rpartition(sep)
        if head and len(tail) <= 40 and any(n in tail.lower().replace(" ", "") for n in names):
            t = head.strip()
            break
    return t.lower()[:120]
