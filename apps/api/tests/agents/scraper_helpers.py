"""Helpers for the Web Scraper Room and Image Room tests: datasets of the room by slug, built from the team file."""

from __future__ import annotations

from aentazo.harness.registry import get_registry
from tests.agents.seo_team_helpers import make_dataset


async def room_dataset(tenant, team: str, slug: str) -> str:
    spec = next(d for d in get_registry().teams[team].datasets if d["slug"] == slug)
    return await make_dataset(tenant, slug, spec["key_field"], spec["fields"], [])
