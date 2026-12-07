"""Typed I/O contracts. Each definition has packages/contracts/schemas/agents/<key>.json:

    {"$id": "...", "title": "...", "input": {JSON Schema of item.data on the way in},
                                    "output": {JSON Schema of item.data of every output item}}

The team runner checks every output item against `output` and reports violations as `contract.violation` events
(items are flagged, the run continues); the test suite checks them strictly."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from aentazo.harness.manifest import Manifest


def repo_root() -> Path:
    from aentazo.core.config import get_settings

    return get_settings().content_root


@lru_cache(maxsize=256)
def _load(path: str, mtime: float) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_contract(ref: str | None) -> dict[str, Any] | None:
    """`packages/contracts/schemas/agents/x.json#/output` → that sub-schema (None if the file is missing)."""
    if not ref:
        return None
    file_part, _, pointer = ref.partition("#")
    path = repo_root() / file_part
    if not path.exists():
        return None
    doc = _load(str(path), path.stat().st_mtime)
    node: Any = doc
    for part in [p for p in pointer.split("/") if p]:
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, dict) else None


def check_output(m: Manifest, items: list[Any], *, limit: int = 20) -> list[str]:
    """Problems of the first `limit` output items against the manifest's output contract."""
    schema = load_contract(m.output_ref)
    if not schema:
        return []
    from jsonschema import Draft202012Validator

    validator = Draft202012Validator(schema)
    problems: list[str] = []
    for i, it in enumerate(items[:limit]):
        data = getattr(it, "data", it)
        for err in validator.iter_errors(data):
            loc = ".".join(str(p) for p in err.absolute_path) or "data"
            problems.append(f"item {i + 1} {loc}: {err.message[:200]}")
            if len(problems) >= 20:
                return problems
    return problems
