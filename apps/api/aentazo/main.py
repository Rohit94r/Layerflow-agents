"""FastAPI application: `uvicorn aentazo.main:app`."""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles

from aentazo.api import (
    admin,
    agents,
    auth,
    connections,
    content,
    dashboard,
    datasets,
    health,
    integrations,
    ops,
    pipelines,
    public,
    research,
    settings,
    siteaudit,
    teams,
    workspaces,
)
from aentazo.core.config import get_settings
from aentazo.core.db import dispose_engine, get_engine
from aentazo.core.errors import install_error_handlers
from aentazo.core.logging import configure_logging, request_id_var

PUBLIC_PREFIX = "/api/public/"
PUBLIC_CORS = {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, POST, OPTIONS",
    "access-control-allow-headers": "Authorization, Content-Type, X-API-Key, Idempotency-Key",
    "access-control-max-age": "86400",
}

log = logging.getLogger("aentazo.http")


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_engine()
    # Agent registry: every manifest, team and runner is validated at startup (problems are logged and served by
    # /api/v1/registry; invalid definitions are left out instead of breaking the API).
    from aentazo.harness.registry import get_registry

    reg = get_registry()
    for problem in reg.check_runners():
        log.warning("agent registry: %s", problem)
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    configure_logging(s.log_level)
    if s.disable_auth:
        log.warning("DISABLE_AUTH=true — authentication, CSRF and session checks are OFF (local development only)")
    app = FastAPI(
        title="Aentazo API",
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
        if not request.url.path.startswith("/site/"):
            response.headers.setdefault("x-frame-options", "DENY")
        if request.url.path.startswith("/api/") and request.url.path != "/api/v1/health":
            log.info(
                "%s %s %s", request.method, request.url.path, response.status_code,
                extra={"path": request.url.path, "status": response.status_code, "latency_ms": int((time.perf_counter() - started) * 1000)},
            )
        return response

    prefix = "/api/v1"
    # Dashboard API (session cookie + CSRF): accounts, workspaces, agents, rooms, workflows, data, integrations, ops.
    for r in (health.router, auth.router, admin.router, settings.router, workspaces.router, agents.router, teams.router, pipelines.router,
              content.router, datasets.router, connections.router, integrations.router, ops.router, research.router, dashboard.router, siteaudit.router):
        app.include_router(r, prefix=prefix)
    # Workspace brain (memory, skills, chat agent). An import error inside it must surface, so only its absence is checked.
    import importlib.util

    if importlib.util.find_spec("aentazo.api.brain") is not None:
        from aentazo.api import brain

        app.include_router(brain.router, prefix=prefix)
    # Public API (API keys): client websites, SDKs, widget, inbound webhooks.
    app.include_router(public.router)

    # Workspace media (uploaded images) and locally staged pages: /site/<workspace>/...
    site_root = Path(s.site_root)
    site_root.mkdir(parents=True, exist_ok=True)
    app.mount("/site", StaticFiles(directory=str(site_root), html=True), name="site")
    return app


app = create_app()
