"""DataForSEO Backlinks API (read-only): referring domains and backlinks for any domain, from the workspace's own
DataForSEO login. Nothing is posted anywhere: this reads link data so the Backlink Monitor can report new / lost /
risky links and find sites that link to competitors but not to you.

Credentials live encrypted in a `dataforseo` connection (login + API password from app.dataforseo.com/api-access).
All calls go through the shared Fetcher (SSRF guard; tests mock api.dataforseo.com). Rank values use the 0-100 scale."""

from __future__ import annotations

from typing import Any

from aentazo.models import Connection
from aentazo.platform.connections import DeliveryError, read_secrets
from aentazo.services.fetcher import Fetcher

KIND = "dataforseo"
API = "https://api.dataforseo.com"
OK = 20000


class DataForSeoError(DeliveryError):
    pass


def bare_domain(value: str) -> str:
    """`https://www.Example.com/path` -> `example.com` (DataForSEO wants no scheme and no www)."""
    v = (value or "").strip().lower()
    for prefix in ("https://", "http://"):
        if v.startswith(prefix):
            v = v[len(prefix):]
    v = v.split("/")[0].split("?")[0].split("#")[0]
    return v.removeprefix("www.")


def credentials(conn: Connection) -> tuple[str, str]:
    login = str((conn.config or {}).get("login") or "").strip()
    password = str(read_secrets(conn).get("password") or "").strip()
    if not login or not password:
        raise DataForSeoError("DataForSEO is not set up yet. Add your API login and password in Connections.")
    return login, password


async def _call(fetcher: Fetcher, conn: Connection, method: str, path: str, body: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    resp = await fetcher.send(method, f"{API}{path}", json_body=body, auth=credentials(conn), timeout_s=90.0)
    if resp.status_code in (401, 403):
        raise DataForSeoError("DataForSEO refused the login. Check the API login and password (not your account password).")
    if resp.status_code == 402:
        raise DataForSeoError("Your DataForSEO balance is empty. Add funds at app.dataforseo.com.")
    if resp.status_code == 429:
        raise DataForSeoError("DataForSEO is rate limiting this account. Try again in a minute.", retryable=True)
    if resp.status_code >= 500:
        raise DataForSeoError(f"DataForSEO answered {resp.status_code}", retryable=True)
    if resp.status_code >= 400:
        raise DataForSeoError(f"DataForSEO answered {resp.status_code}")
    data = resp.json()
    if data.get("status_code") not in (None, OK):
        raise DataForSeoError(f"DataForSEO: {data.get('status_message') or data.get('status_code')}")
    return data


def _result(data: dict[str, Any]) -> dict[str, Any]:
    tasks = data.get("tasks") or []
    if not tasks:
        return {}
    task = tasks[0]
    if task.get("status_code") not in (None, OK):
        raise DataForSeoError(f"DataForSEO: {task.get('status_message') or task.get('status_code')}")
    res = task.get("result") or []
    out = dict(res[0]) if res else {}
    out["_cost"] = float(task.get("cost") or 0.0)
    return out


async def balance(fetcher: Fetcher, conn: Connection) -> float | None:
    data = await _call(fetcher, conn, "GET", "/v3/appendix/user_data")
    money = (((data.get("tasks") or [{}])[0].get("result") or [{}])[0].get("money") or {})
    value = money.get("balance")
    return float(value) if value is not None else None


async def referring_domains(fetcher: Fetcher, conn: Connection, target: str, *, limit: int = 500, status: str = "live") -> dict[str, Any]:
    """{total, cost, items:[{domain, rank, backlinks, referring_pages, spam_score, first_seen, lost_date}]} sorted by rank."""
    body = [{"target": bare_domain(target), "limit": max(1, min(int(limit), 1000)), "order_by": ["rank,desc"],
             "backlinks_status_type": status, "exclude_internal_backlinks": True, "rank_scale": "one_hundred"}]
    res = _result(await _call(fetcher, conn, "POST", "/v3/backlinks/referring_domains/live", body))
    items = [{"domain": str(i.get("domain") or "").lower(), "rank": int(i.get("rank") or 0), "backlinks": int(i.get("backlinks") or 0),
              "referring_pages": int(i.get("referring_pages") or 0), "spam_score": int(i.get("backlinks_spam_score") or 0),
              "first_seen": i.get("first_seen"), "lost_date": i.get("lost_date")}
             for i in res.get("items") or [] if i.get("domain")]
    return {"total": int(res.get("total_count") or len(items)), "cost": res.get("_cost", 0.0), "items": items}


async def backlinks(fetcher: Fetcher, conn: Connection, target: str, *, limit: int = 200, status: str = "live") -> dict[str, Any]:
    """{total, cost, items:[{domain, url_from, url_to, anchor, dofollow, rank, spam_score, first_seen, last_seen, is_new, is_lost}]}."""
    body = [{"target": bare_domain(target), "mode": "as_is", "limit": max(1, min(int(limit), 1000)), "order_by": ["rank,desc"],
             "backlinks_status_type": status, "exclude_internal_backlinks": True, "rank_scale": "one_hundred"}]
    res = _result(await _call(fetcher, conn, "POST", "/v3/backlinks/backlinks/live", body))
    items = [{"domain": str(i.get("domain_from") or "").lower().removeprefix("www."), "url_from": i.get("url_from"), "url_to": i.get("url_to"),
              "anchor": (i.get("anchor") or i.get("alt") or "") if isinstance(i.get("anchor") or i.get("alt") or "", str) else "",
              "dofollow": bool(i.get("dofollow")), "rank": int(i.get("rank") or 0), "spam_score": int(i.get("backlink_spam_score") or 0),
              "first_seen": i.get("first_seen"), "last_seen": i.get("last_seen"), "is_new": bool(i.get("is_new")), "is_lost": bool(i.get("is_lost"))}
             for i in res.get("items") or [] if i.get("domain_from")]
    return {"total": int(res.get("total_count") or len(items)), "cost": res.get("_cost", 0.0), "items": items}
