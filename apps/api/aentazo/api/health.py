"""System health: GET /api/v1/health (no login; used by Docker, Caddy, monitors and the dashboard's status dot).
Every check reads the real system: database (Neon/Postgres or SQLite), model endpoint, worker heartbeats, disk."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo import __version__
from aentazo.core.config import get_settings
from aentazo.core.db import utcnow
from aentazo.core.deps import get_db
from aentazo.models import WorkerHeartbeat
from aentazo.providers.registry import get_provider
from aentazo.services.alerts import disk_usage

router = APIRouter(tags=["health"])


def _iso(dt: Any) -> str | None:
    return dt.isoformat() if dt else None


async def model_health() -> dict[str, Any]:
    """The model endpoint answers and the configured fast / writer / embed models are pulled."""
    s = get_settings()
    provider = get_provider()
    h = await provider.health()
    wanted = sorted({m for m in (s.model_fast, s.model_writer, s.model_embed, s.model_vision) if m})
    have = set(h.models)

    def present(m: str) -> bool:
        return m in have or f"{m}:latest" in have or (m.endswith(":latest") and m[:-7] in have)

    missing = [m for m in wanted if not present(m)] if h.ok and provider.name != "mock" else []
    status = "ok" if h.ok and not missing else ("degraded" if h.ok else "down")
    return {
        "status": status,
        "provider": provider.name,
        "base_url": h.base_url,
        "models": h.models,
        "configured": wanted,
        "missing": missing,
        "latency_ms": h.latency_ms,
        "detail": h.detail or (f"Models not pulled: {', '.join(missing)} (run: ollama pull <model>)" if missing else None),
        "is_mock": provider.name == "mock",
    }


async def worker_health(db: AsyncSession) -> dict[str, Any]:
    rows = (await db.execute(select(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen.desc()))).scalars().all()
    if not rows:
        return {"status": "down", "last_seen": None, "workers": 0, "detail": "No worker has reported in. Start: python -m aentazo.worker"}
    newest = rows[0]
    age = (utcnow() - newest.last_seen).total_seconds()
    alive = [r for r in rows if (utcnow() - r.last_seen).total_seconds() < 90]
    status = "ok" if age < 90 else ("stale" if age < 600 else "down")
    return {
        "status": status,
        "last_seen": _iso(newest.last_seen),
        "age_s": int(age),
        "workers": len(alive),
        "running": {k: v for r in alive for k, v in (r.info or {}).get("running", {}).items()},
    }


@router.get("/health")
async def health(db: AsyncSession = Depends(get_db)):
    s = get_settings()
    checks: dict[str, Any] = {}
    started = time.perf_counter()
    try:
        await db.execute(text("SELECT 1"))
        backend = "sqlite" if s.is_sqlite else ("neon" if ".neon.tech" in s.database_url else "postgresql")
        checks["database"] = {"status": "ok", "latency_ms": int((time.perf_counter() - started) * 1000), "backend": backend}
    except Exception as exc:  # pragma: no cover - surfaced to operators
        checks["database"] = {"status": "down", "detail": str(exc)[:200]}
        return {"status": "down", "checks": checks, "version": __version__, "time": _iso(utcnow())}
    checks["model"] = await model_health()
    checks["worker"] = await worker_health(db)
    du = disk_usage()
    checks["disk"] = {"status": "ok" if du["used_pct"] < s.disk_alert_pct else "degraded", **du}
    statuses = [c["status"] for c in checks.values()]
    overall = "ok" if all(x == "ok" for x in statuses) else ("down" if checks["database"]["status"] == "down" else "degraded")
    return {"status": overall, "checks": checks, "version": __version__, "time": _iso(utcnow())}
