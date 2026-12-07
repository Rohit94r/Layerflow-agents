"""FastAPI application: `uvicorn app.main:app`."""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

from app.core.config import get_settings
from app.core.db import dispose_engine, get_engine
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging, request_id_var
from app.platform.routers import (
    admin,
    agents,
    auth,
    connections,
    content,
    datasets,
    health,
    ops,
    outreach,
    pipelines,
    public,
    workspaces,
)

PUBLIC_PREFIX = "/api/public/"
PUBLIC_CORS = {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, POST, OPTIONS",
    "access-control-allow-headers": "Authorization, Content-Type, X-API-Key, Idempotency-Key",
    "access-control-max-age": "86400",
}

log = logging.getLogger("app.http")


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_engine()
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    configure_logging(s.log_level)
    if s.disable_auth:
        log.warning("DISABLE_AUTH=true — authentication, CSRF and session checks are OFF (local development only)")
    app = FastAPI(
        title="LayerFlow Agents API",
        version="1.0.0",
        docs_url="/api/v1/docs" if not s.is_production else None,
        openapi_url="/api/v1/openapi.json" if not s.is_production else None,
        lifespan=lifespan,
    )
    install_error_handlers(app)

    @app.middleware("http")
    async def _context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        request_id_var.set(rid)
        started = time.perf_counter()
        public = request.url.path.startswith(PUBLIC_PREFIX)
        if public and request.method == "OPTIONS":
            return Response(status_code=204, headers=PUBLIC_CORS)
        response = await call_next(request)
        if public:
            # Open CORS only for the key-authenticated public API; the dashboard API stays same-origin.
            response.headers.update(PUBLIC_CORS)
        response.headers["x-request-id"] = rid
        response.headers.setdefault("x-content-type-options", "nosniff")
        response.headers.setdefault("referrer-policy", "same-origin")
        response.headers.setdefault("x-frame-options", "DENY")
        if request.url.path.startswith("/api/") and request.url.path != "/api/v1/health":
            log.info(
                "%s %s %s", request.method, request.url.path, response.status_code,
                extra={"path": request.url.path, "status": response.status_code, "latency_ms": int((time.perf_counter() - started) * 1000)},
            )
        return response

    prefix = "/api/v1"
    for r in (health.router, auth.router, admin.router, workspaces.router, agents.router, pipelines.router, content.router, datasets.router,
              connections.router, outreach.router, ops.router):
        app.include_router(r, prefix=prefix)
    app.include_router(public.router)  # /api/public/v1: API-key access for client websites
    return app


app = create_app()
