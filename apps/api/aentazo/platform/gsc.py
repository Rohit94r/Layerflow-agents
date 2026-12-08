"""Google Search Console (read-only): OAuth for a workspace connection, and the Search Analytics query.

The workspace owner connects once with Google (scope webmasters.readonly, offline access). The refresh token is stored
encrypted in a `google_search_console` connection; access tokens live only in memory. All calls go through the shared
Fetcher (SSRF guard, tests mock the Google hosts). Nothing here writes to Search Console."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from urllib.parse import quote, urlencode

from aentazo.core.config import get_settings
from aentazo.models import Connection
from aentazo.platform.connections import DeliveryError, read_secrets
from aentazo.services.fetcher import Fetcher

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/webmasters/v3"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly openid email"
KIND = "google_search_console"


class GscError(DeliveryError):
    pass


def redirect_uri() -> str:
    return f"{get_settings().app_base_url.rstrip('/')}/api/v1/integrations/gsc/callback"


def auth_url(state: str) -> str:
    s = get_settings()
    return AUTH_URL + "?" + urlencode({"client_id": s.google_client_id.strip(), "redirect_uri": redirect_uri(), "response_type": "code",
                                      "scope": SCOPE, "state": state, "access_type": "offline", "prompt": "consent",
                                      "include_granted_scopes": "true"})


async def _token(fetcher: Fetcher, data: dict[str, str]) -> dict[str, Any]:
    s = get_settings()
    resp = await fetcher.send("POST", TOKEN_URL, data={**data, "client_id": s.google_client_id.strip(), "client_secret": s.google_client_secret.strip()})
    if resp.status_code != 200:
        raise GscError(f"Google refused the sign-in ({resp.status_code}). Connect Search Console again.")
    return resp.json()


async def exchange_code(fetcher: Fetcher, code: str) -> dict[str, Any]:
    tok = await _token(fetcher, {"code": code, "redirect_uri": redirect_uri(), "grant_type": "authorization_code"})
    if not tok.get("refresh_token"):
        raise GscError("Google did not return offline access. Remove the app at myaccount.google.com/permissions and connect again.")
    return tok


async def access_token(fetcher: Fetcher, conn: Connection) -> str:
    refresh = read_secrets(conn).get("refresh_token")
    if not refresh:
        raise GscError("Search Console is not connected yet. Press 'Connect with Google'.")
    return str((await _token(fetcher, {"refresh_token": refresh, "grant_type": "refresh_token"})).get("access_token") or "")


async def _get(fetcher: Fetcher, token: str, path: str) -> Any:
    resp = await fetcher.send("GET", f"{API}{path}", headers={"Authorization": f"Bearer {token}"})
    if resp.status_code in (401, 403):
        raise GscError("Google denied access to Search Console. Connect again with an account that owns the property.")
    if resp.status_code >= 400:
        raise GscError(f"Search Console answered {resp.status_code}")
    return resp.json()


async def list_sites(fetcher: Fetcher, token: str) -> list[dict[str, str]]:
    data = await _get(fetcher, token, "/sites")
    return [{"property": e["siteUrl"], "level": e.get("permissionLevel", "")} for e in data.get("siteEntry") or []
            if e.get("permissionLevel") != "siteUnverifiedUser"]


def pick_property(sites: list[dict[str, str]], website: str | None) -> str | None:
    """The property that matches the workspace website (domain property first), else the only one."""
    host = (website or "").lower().replace("https://", "").replace("http://", "").split("/")[0].removeprefix("www.")
    if host:
        for want in (f"sc-domain:{host}",):
            for s in sites:
                if s["property"].lower() == want:
                    return s["property"]
        for s in sites:
            if host in s["property"].lower().replace("www.", ""):
                return s["property"]
    return sites[0]["property"] if len(sites) == 1 else None


async def search_analytics(fetcher: Fetcher, token: str, site: str, *, dimensions: list[str], days: int = 28, rows: int = 1000) -> list[dict[str, Any]]:
    end = date.today() - timedelta(days=2)  # Search Console data lags about two days
    body = {"startDate": (end - timedelta(days=days)).isoformat(), "endDate": end.isoformat(), "dimensions": dimensions,
            "rowLimit": max(1, min(int(rows), 5000)), "dataState": "final"}
    resp = await fetcher.send("POST", f"{API}/sites/{quote(site, safe='')}/searchAnalytics/query", json_body=body,
                              headers={"Authorization": f"Bearer {token}"})
    if resp.status_code in (401, 403):
        raise GscError(f"This Google account has no access to {site}. Pick the property you own.")
    if resp.status_code >= 400:
        raise GscError(f"Search Console answered {resp.status_code}")
    out = []
    for r in resp.json().get("rows") or []:
        rec = dict(zip(dimensions, r.get("keys") or [], strict=False))
        rec.update(clicks=int(r.get("clicks") or 0), impressions=int(r.get("impressions") or 0), ctr=float(r.get("ctr") or 0.0),
                   position=round(float(r.get("position") or 0.0), 1))
        out.append(rec)
    return out
