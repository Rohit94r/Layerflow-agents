"""City reference lists (config/cities/<region>.yaml): slug, display name, state and search aliases."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

import yaml


@dataclass(frozen=True)
class City:
    slug: str
    name: str
    state: str
    aliases: tuple[str, ...]
    tier: int = 2

    def names(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys([self.slug.replace("-", " "), self.name.lower(), *(a.lower() for a in self.aliases)]))


@lru_cache(maxsize=8)
def _load(path: str) -> tuple[City, ...]:
    from pathlib import Path

    p = Path(path)
    if not p.is_file():
        return ()
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return tuple(City(slug=str(c["slug"]), name=str(c.get("name") or c["slug"]), state=str(c.get("state") or ""),
                      aliases=tuple(str(a) for a in c.get("aliases") or []), tier=int(c.get("tier") or 2)) for c in data.get("cities") or [] if isinstance(c, dict))


def cities(region: str = "india") -> tuple[City, ...]:
    from aentazo.core.config import get_settings

    return _load(str(get_settings().config_dir / "cities" / f"{region}.yaml"))


def by_slug(region: str = "india") -> dict[str, City]:
    return {c.slug: c for c in cities(region)}


def normalise_city(value: str, region: str = "india") -> str:
    """'Bengaluru' / 'bangalore' / 'Bangalore ' → 'bangalore' (the slug); unknown cities become a clean slug."""
    v = re.sub(r"\s+", " ", (value or "").strip().lower())
    for c in cities(region):
        if v in c.names():
            return c.slug
    return re.sub(r"[^a-z0-9]+", "-", v).strip("-")


def display_name(slug: str, region: str = "india") -> str:
    c = by_slug(region).get(slug)
    return c.name if c else slug.replace("-", " ").title()


def mentioned(text: str, region: str = "india") -> dict[str, int]:
    """How often each known city is mentioned in `text` (word-boundary matches of its names), most first."""
    t = (text or "").lower()
    out: dict[str, int] = {}
    for c in cities(region):
        n = 0
        for name in c.names():
            if len(name) < 3:
                continue
            n += len(re.findall(rf"(?<![a-z]){re.escape(name)}(?![a-z])", t))
        if n:
            out[c.slug] = n
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))
