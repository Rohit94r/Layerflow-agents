"""Mocked websites for the Aentazo agent tests. Every module in this package may define

    def route(request: httpx.Request) -> httpx.Response | None

and is asked in turn (alphabetical order) after the platform fixtures in conftest.py / web_fixtures.py. Return
None for requests you do not serve. Use your own hostnames (e.g. collegeapplier.example.com, leads.example.com)
so modules never overlap."""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from functools import lru_cache

import httpx


@lru_cache(maxsize=1)
def _routes() -> list[Callable[[httpx.Request], httpx.Response | None]]:
    out = []
    for mod in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        module = importlib.import_module(f"{__name__}.{mod.name}")
        fn = getattr(module, "route", None)
        if callable(fn):
            out.append(fn)
    return out


def route(request: httpx.Request) -> httpx.Response | None:
    for fn in _routes():
        res = fn(request)
        if res is not None:
            return res
    return None
