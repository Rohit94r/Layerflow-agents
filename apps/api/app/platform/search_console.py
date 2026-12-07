"""Google Search Console (`search_console` connection): the client's real queries, positions, clicks and impressions.

Auth is a Google **service account** (read-only scope), so the client does not need an OAuth flow: they create a key, paste
the JSON once and add the service account's e-mail as a user of their Search Console property. The private key is stored
encrypted like every other connection secret. Tokens are exchanged only with Google's own token endpoint and cached in
memory for 50 minutes; all calls go through the shared fetcher."""

from __future__ import annotations

import base64
import json
import time
from typing import Any
from urllib.parse import quote, urlsplit

from app.models import Connection
from app.platform.connections import DeliveryError, _check, _send, read_secrets
from app.services.fetcher import Fetcher

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
API = "https://searchconsole.googleapis.com/webmasters/v3"
GOOGLE_TOKEN_HOSTS = {"oauth2.googleapis.com"}
_TOKENS: dict[str, tuple[str, float]] = {}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def service_account(conn: Connection) -> dict[str, Any]:
    raw = read_secrets(conn).get("service_account_json") or ""
    try:
        info = json.loads(raw)
    except ValueError as exc:
        raise DeliveryError("The service account key is not valid JSON: paste the whole file Google gave you") from exc
    if not isinstance(info, dict) or not info.get("client_email") or "BEGIN PRIVATE KEY" not in str(info.get("private_key", "")):
        raise DeliveryError("The service account key is missing client_email or private_key: create a JSON key in Google Cloud and paste all of it")
    token_uri = str(info.get("token_uri") or "https://oauth2.googleapis.com/token")
    if urlsplit(token_uri).hostname not in GOOGLE_TOKEN_HOSTS:
        raise DeliveryError("Refusing a service account whose token_uri is not Google's (oauth2.googleapis.com)")
    info["token_uri"] = token_uri
    return info


def sign_jwt(info: dict[str, Any], *, now: int | None = None) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    iat = now or int(time.time())
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64(json.dumps({"iss": info["client_email"], "scope": SCOPE, "aud": info["token_uri"], "iat": iat, "exp": iat + 3000}).encode())
    try:
        key = serialization.load_pem_private_key(info["private_key"].encode(), password=None)
        sig = key.sign(f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except (ValueError, TypeError) as exc:
        raise DeliveryError("The service account private key could not be read: paste the original JSON file unchanged") from exc
    return f"{head}.{claims}.{_b64(sig)}"


async def access_token(conn: Connection, fetcher: Fetcher) -> str:
    cached = _TOKENS.get(str(conn.id))
    if cached and cached[1] > time.time():
        return cached[0]
    info = service_account(conn)
    resp = await _send(fetcher, "POST", info["token_uri"], data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": sign_jwt(info)})
    if resp.status_code >= 400:
        try:
            err = resp.json()
            why = f"{err.get('error')}: {err.get('error_description')}"
        except ValueError:
            why = resp.text[:160]
        raise DeliveryError(f"Google refused the service account ({resp.status_code}: {why})")
    token = (resp.json() or {}).get("access_token")
    if not token:
        raise DeliveryError("Google did not return an access token")
    _TOKENS[str(conn.id)] = (token, time.time() + 50 * 60)
    return token


def forget_token(conn: Connection) -> None:
    _TOKENS.pop(str(conn.id), None)


async def query(conn: Connection, fetcher: Fetcher, *, start: str, end: str, dimensions: list[str], row_limit: int = 1000,
                filters: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Search Analytics rows: [{keys: [...], clicks, impressions, ctr, position}]. Dates are YYYY-MM-DD."""
    site = (conn.config or {}).get("site")
    if not site:
        raise DeliveryError("The Search Console property (site) is not set on this connection")
    body: dict[str, Any] = {"startDate": start, "endDate": end, "dimensions": dimensions, "rowLimit": max(1, min(row_limit, 25000)), "dataState": "final"}
    if filters:
        body["dimensionFilterGroups"] = [{"filters": filters}]
    for attempt in (1, 2):
        token = await access_token(conn, fetcher)
        resp = await _send(fetcher, "POST", f"{API}/sites/{quote(site, safe='')}/searchAnalytics/query",
                           headers={"Authorization": f"Bearer {token}"}, json_body=body)
        if resp.status_code == 401 and attempt == 1:  # token revoked / expired early: get a new one once
            forget_token(conn)
            continue
        if resp.status_code == 403:
            email = service_account(conn)["client_email"]
            raise DeliveryError(f"Search Console says no access to {site}. In Search Console → Settings → Users and permissions, add {email} "
                                "as a user (Restricted is enough), and check the property name matches exactly.")
        return (_check(resp, "Google Search Console") or {}).get("rows") or []
    raise DeliveryError("Google Search Console refused the token twice")


async def check(conn: Connection, fetcher: Fetcher) -> str:
    """Connection test: authenticate and confirm the property is visible to the service account."""
    token = await access_token(conn, fetcher)
    resp = await _send(fetcher, "GET", f"{API}/sites", headers={"Authorization": f"Bearer {token}"})
    sites = {s.get("siteUrl"): s.get("permissionLevel") for s in (_check(resp, "Google Search Console") or {}).get("siteEntry") or []}
    site = (conn.config or {}).get("site")
    if site not in sites:
        email = service_account(conn)["client_email"]
        have = ", ".join(sorted(sites)) or "none"
        raise DeliveryError(f"Signed in, but {site} is not visible. Add {email} as a user in Search Console. Properties it can see: {have}")
    return f"Connected to {site} ({sites[site]})"
