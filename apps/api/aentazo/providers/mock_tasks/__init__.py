"""Mock outputs for the Aentazo agents' model tasks (MODEL_PROVIDER=mock is for tests/CI only; production rejects it).

Every module in this package defines `TASKS: dict[str, Callable[[dict], dict]]` mapping a model task name (the
`task=` an agent passes to `call.model()`) to a deterministic, extractive function of the call's `context` that
returns JSON valid for the agent's pydantic schema. Task names must be unique across modules."""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from functools import lru_cache
from typing import Any


@lru_cache(maxsize=1)
def harness_tasks() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    out: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}
    for mod in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        module = importlib.import_module(f"{__name__}.{mod.name}")
        for name, fn in (getattr(module, "TASKS", None) or {}).items():
            if name in out:
                raise RuntimeError(f"mock task '{name}' is defined twice (in {mod.name})")
            out[name] = fn
    return out
