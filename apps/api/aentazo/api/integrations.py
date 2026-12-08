"""Google Search Console connect flow (read-only OAuth). The browser is sent to Google, comes back to the callback, and
the refresh token is stored encrypted in the workspace's `google_search_console` connection."""

from __future__ import annotations

import json
import secrets as pysecrets
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.core.audit import audit
from aentazo.core.config import get_settings
from aentazo.core.deps import Principal, get_db, require
from aentazo.core.errors import ApiError
from aentazo.core.security import encrypt_secret
from aentazo.models import Connection, Tenant
from aentazo.platform import gsc
from aentazo.platform.connections import read_secrets
from aentazo.platform.net import new_fetcher

router = APIRouter(tags=["integrations"])
STATE_COOKIE = "lf_gsc_state"
BACK = "/connections"


def _back(status: str) -> RedirectResponse:
    resp = RedirectResponse(f"{BACK}?{urlencode({'gsc': status})}", status_code=303)
    resp.delete_cookie(STATE_COOKIE, path="/")
    return resp


@router.get("/integrations/gsc/start")
async def gsc_start(principal: Principal = Depends(require("integrations.manage"))):
    s = get_settings()
    if not s.google_enabled:
        raise ApiError(400, "google_disabled", "Google sign-in is not configured on this server, so Search Console cannot be connected")
    state = pysecrets.token_urlsafe(24)
    resp = RedirectResponse(gsc.auth_url(state), status_code=303)
    resp.set_cookie(STATE_COOKIE, state, max_age=600, httponly=True, samesite="lax", secure=s.secure_cookies, path="/")
    return resp


@router.get("/integrations/gsc/callback")
async def gsc_callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None,
                       principal: Principal = Depends(require("integrations.manage")), db: AsyncSession = Depends(get_db)):
    if error or not code or not state:
        return _back("cancelled")
    expected = request.cookies.get(STATE_COOKIE) or ""
    if not expected or not pysecrets.compare_digest(expected, state):
        return _back("state")
    fetcher = new_fetcher()
    try:
        tok = await gsc.exchange_code(fetcher, code)
        sites = await gsc.list_sites(fetcher, tok["access_token"])
    except gsc.GscError:
        return _back("failed")
    finally:
        await fetcher.close()
    tenant = await db.get(Tenant, principal.tenant_id)
    conn = (await db.execute(select(Connection).where(Connection.tenant_id == principal.tenant_id, Connection.kind == gsc.KIND)
                             .order_by(Connection.created_at).limit(1))).scalar_one_or_none()
    if conn is None:
        conn = Connection(tenant_id=principal.tenant_id, name="Google Search Console", kind=gsc.KIND, config={})
        db.add(conn)
    sec = read_secrets(conn)
    sec["refresh_token"] = tok["refresh_token"]
    conn.secrets_enc = encrypt_secret(json.dumps(sec))
    cfg = dict(conn.config or {})
    from aentazo.api.teams import workspace_website

    chosen = gsc.pick_property(sites, await workspace_website(db, tenant))
    if chosen and not cfg.get("property"):
        cfg["property"] = chosen
    cfg["properties"] = [x["property"] for x in sites][:50]
    conn.config = cfg
    conn.last_error = None
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="connection.gsc_connected", entity="connection",
          entity_id=conn.id, detail={"message": "Google Search Console connected (read-only)", "properties": len(sites)})
    await db.commit()
    return _back("connected" if cfg.get("property") else "pick")
