"""HTTP clients for the Lead Generation connections: Instantly (cold e-mail campaigns), PandaDoc (proposals) and the
three Google Maps providers (SerpApi, Google Places API (New), Apify). Every call goes through the shared Fetcher's
SSRF guard and the connection layer's `_send` / `_check` (plain-language errors, redacted URLs, delivery log), and the
host must be one of the provider's own hosts (nothing else is ever contacted)."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import quote, urlsplit

from aentazo.models import Connection
from aentazo.platform.connections import DeliveryError, _check, _send, missing_fields, read_secrets
from aentazo.services.fetcher import Fetcher

INSTANTLY_BASE = "https://api.instantly.ai"
PANDADOC_BASE = "https://api.pandadoc.com"
SERPAPI_URL = "https://serpapi.com/search.json"
SERPAPI_ACCOUNT_URL = "https://serpapi.com/account"
PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
APIFY_BASE = "https://api.apify.com"
DEFAULT_ACTOR = "compass~crawler-google-places"
PLACES_FIELDS = ("places.id,places.displayName,places.formattedAddress,places.nationalPhoneNumber,places.websiteUri,"
                 "places.googleMapsUri,places.rating,places.userRatingCount,places.primaryTypeDisplayName")

ALLOWED_HOSTS: dict[str, frozenset[str]] = {
    "instantly": frozenset({"api.instantly.ai"}), "pandadoc": frozenset({"api.pandadoc.com"}), "serpapi": frozenset({"serpapi.com"}),
    "google_places": frozenset({"places.googleapis.com"}), "apify": frozenset({"api.apify.com"}),
}
PLACES_PROVIDERS = ("serpapi", "google_places", "apify")
PANDADOC_POLL_S = 1.0  # seconds between status checks while a new document is still being created


def _ready(conn: Connection, kind: str) -> tuple[dict[str, Any], dict[str, str]]:
    if conn.kind != kind:
        raise DeliveryError(f"{conn.name} is not a {kind} connection")
    missing = missing_fields(conn)
    if missing:
        raise DeliveryError(f"{conn.name} is missing: {', '.join(missing)}")
    return conn.config or {}, read_secrets(conn)


def api_url(conn: Connection, path: str, default_base: str | None = None) -> str:
    """Base URL (connection setting or the provider default) + path; https and the provider's own host only."""
    base = ((conn.config or {}).get("base_url") or default_base or "").rstrip("/")
    url = base + "/" + path.lstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" or (parts.hostname or "").lower() not in ALLOWED_HOSTS.get(conn.kind, frozenset()):
        raise DeliveryError(f"Host '{parts.hostname}' is not allowed for {conn.name}; {conn.kind} only talks to "
                            f"{', '.join(sorted(ALLOWED_HOSTS.get(conn.kind, [])))}")
    return url


def _fixed(conn: Connection, url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    if host not in ALLOWED_HOSTS.get(conn.kind, frozenset()):
        raise DeliveryError(f"Host '{host}' is not allowed for {conn.name}")
    return url


def _text(v: Any) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s or None


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def _place(name: Any, address: Any, phone: Any, website: Any, maps_url: Any, rating: Any, reviews: Any, category: Any, place_id: Any) -> dict[str, Any]:
    pid = _text(place_id)
    n_reviews = _num(reviews)
    return {"name": _text(name), "address": _text(address), "phone": _text(phone), "website": _text(website),
            "maps_url": _text(maps_url) or (f"https://www.google.com/maps/place/?q=place_id:{pid}" if pid else None),
            "rating": _num(rating), "reviews": int(n_reviews) if n_reviews is not None else None, "category": _text(category), "place_id": pid}


# ---------------------------------------------------------------- places search (three providers, one shape)
async def places_search(conn: Connection, query: str, region: str, limit: int, fetcher: Fetcher) -> dict[str, Any]:
    limit = max(1, min(int(limit or 10), 60))
    q = f"{query} in {region}".strip() if region and region.lower() not in query.lower() else query
    if conn.kind == "serpapi":
        _, secrets = _ready(conn, "serpapi")
        url = _fixed(conn, f"{SERPAPI_URL}?engine=google_maps&type=search&q={quote(q)}&api_key={quote(secrets['api_key'])}")
        data = _check(await _send(fetcher, "GET", url, headers={"Accept": "application/json"}), "SerpApi")
        if isinstance(data, dict) and data.get("error") and not data.get("local_results"):
            if "hasn't returned any results" in str(data["error"]).lower():
                return {"results": [], "provider": "serpapi"}
            raise DeliveryError(f"SerpApi: {str(data['error'])[:160]}")
        rows = (data.get("local_results") if isinstance(data, dict) else None) or []
        results = [_place(r.get("title"), r.get("address"), r.get("phone"), r.get("website"), None, r.get("rating"), r.get("reviews"),
                          r.get("type") or (r.get("types") or [None])[0], r.get("place_id")) for r in rows if isinstance(r, dict)]
    elif conn.kind == "google_places":
        _, secrets = _ready(conn, "google_places")
        resp = await _send(fetcher, "POST", _fixed(conn, PLACES_URL), json_body={"textQuery": q, "pageSize": min(limit, 20)},
                           headers={"X-Goog-Api-Key": secrets["api_key"], "X-Goog-FieldMask": PLACES_FIELDS})
        data = _check(resp, "Google Places")
        results = [_place((r.get("displayName") or {}).get("text"), r.get("formattedAddress"), r.get("nationalPhoneNumber"), r.get("websiteUri"),
                          r.get("googleMapsUri"), r.get("rating"), r.get("userRatingCount"), (r.get("primaryTypeDisplayName") or {}).get("text"),
                          r.get("id")) for r in (data.get("places") if isinstance(data, dict) else None) or [] if isinstance(r, dict)]
    elif conn.kind == "apify":
        cfg, secrets = _ready(conn, "apify")
        actor = quote(str(cfg.get("actor_id") or DEFAULT_ACTOR), safe="~")
        url = _fixed(conn, f"{APIFY_BASE}/v2/acts/{actor}/run-sync-get-dataset-items?format=json&clean=true")
        body: dict[str, Any] = {"searchStringsArray": [query], "maxCrawledPlacesPerSearch": limit, "language": "en",
                      "deeperCityScrape": False}
        if region:
            body["locationQuery"] = region
        resp = await _send(fetcher, "POST", url, json_body=body, timeout_s=170.0,
                           headers={"Authorization": f"Bearer {secrets['api_token']}", "Accept": "application/json"})
        data = _check(resp, "Apify")
        items = data if isinstance(data, list) else []
        results = [_place(r.get("title"), r.get("address"), r.get("phone") or r.get("phoneUnformatted"), r.get("website"), r.get("url"),
                          r.get("totalScore"), r.get("reviewsCount"), r.get("categoryName"), r.get("placeId")) for r in items if isinstance(r, dict)]
    else:
        raise DeliveryError(f"{conn.name} is not a Maps provider (use SerpApi, Google Places or Apify)")
    return {"results": [r for r in results if r["name"]][:limit], "provider": conn.kind}


# ---------------------------------------------------------------- Instantly (API v2, Bearer key)
def _html(body: str) -> str:
    return body if "<" in body and ">" in body else body.replace("\r\n", "\n").replace("\n", "<br>")


def _instantly_headers(secrets: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {secrets['api_key']}", "Content-Type": "application/json", "Accept": "application/json"}


def _clean_variants(variants: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{"subject": str(v.get("subject") or "").strip()[:300], "body": _html(str(v.get("body") or "").strip())}
            for v in variants if isinstance(v, dict) and str(v.get("subject") or "").strip() and str(v.get("body") or "").strip()]


async def instantly_create_campaign(conn: Connection, name: str, variants: list[dict[str, str]], leads: list[dict[str, Any]],
                                    activate: bool, fetcher: Fetcher, steps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Create the campaign (paused / draft), add its leads, and activate only when asked. Shape follows the Instantly
    API v2 reference (POST /api/v2/campaigns, POST /api/v2/leads, POST /api/v2/campaigns/{id}/activate); it could not be
    verified against a live account here, so the connection Test and a first small campaign are the real check."""
    _, secrets = _ready(conn, "instantly")
    headers = _instantly_headers(secrets)
    # `steps` ([{delay, variants:[{subject, body}]}]) gives a multi-step sequence; otherwise `variants` is one first step.
    seq = [{"type": "email", "delay": int(st.get("delay") or 0), "variants": _clean_variants(st.get("variants") or [])}
           for st in (steps or []) if isinstance(st, dict)]
    seq = [st for st in seq if st["variants"]]
    if not seq:
        clean = _clean_variants(variants)
        seq = [{"type": "email", "delay": 0, "variants": clean}] if clean else []
    if not seq:
        raise ValueError("campaign.create needs at least one variant with a subject and a body")
    seen: set[str] = set()
    people: list[dict[str, Any]] = []
    for lead in leads:
        email = str((lead or {}).get("email") or "").strip().lower()
        if email and "@" in email and email not in seen:
            seen.add(email)
            people.append({**lead, "email": email})
    schedule = {"schedules": [{"name": "Weekdays", "timing": {"from": "09:00", "to": "17:00"}, "timezone": "America/Chicago",
                               "days": {"0": False, "1": True, "2": True, "3": True, "4": True, "5": True, "6": False}}]}
    payload = {"name": name[:200], "campaign_schedule": schedule, "sequences": [{"steps": seq}], "email_gap": 10, "daily_limit": 50,
               "stop_on_reply": True, "stop_on_auto_reply": True, "text_only": False}
    created = _check(await _send(fetcher, "POST", api_url(conn, "/api/v2/campaigns", INSTANTLY_BASE), log=(conn, "campaign.create"),
                                 headers=headers, content=json.dumps(payload).encode()), "Instantly")
    campaign_id = str((created or {}).get("id") or "")
    if not campaign_id:
        raise DeliveryError("Instantly did not return a campaign id")
    added = failed = 0
    for lead in people:
        body = {"campaign": campaign_id, "email": lead["email"], "first_name": lead.get("first_name") or None,
                "company_name": lead.get("company_name") or None, "personalization": lead.get("personalization") or None,
                "website": lead.get("website") or None}
        resp = await _send(fetcher, "POST", api_url(conn, "/api/v2/leads", INSTANTLY_BASE), headers=headers,
                           content=json.dumps({k: v for k, v in body.items() if v is not None}).encode())
        if resp.status_code in (401, 403, 429) or resp.status_code >= 500:
            _check(resp, "Instantly")  # credentials / rate limit / outage stop the batch (partial work is reported by the error)
        if resp.status_code < 400:
            added += 1
        else:
            failed += 1
    status = "paused"
    if activate and added:
        _check(await _send(fetcher, "POST", api_url(conn, f"/api/v2/campaigns/{quote(campaign_id)}/activate", INSTANTLY_BASE),
                           log=(conn, "campaign.activate"), headers=headers, content=b"{}"), "Instantly")
        status = "active"
    return {"campaign_id": campaign_id, "leads_added": added, "leads_failed": failed, "status": status}


async def instantly_ping(conn: Connection, fetcher: Fetcher) -> str:
    _, secrets = _ready(conn, "instantly")
    _check(await _send(fetcher, "GET", api_url(conn, "/api/v2/campaigns?limit=1", INSTANTLY_BASE), headers=_instantly_headers(secrets)), "Instantly")
    return "Instantly accepted the API key (read-only campaign list)"


# ---------------------------------------------------------------- PandaDoc (public API v1, "API-Key <key>")
def _pandadoc_headers(secrets: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"API-Key {secrets['api_key']}", "Content-Type": "application/json", "Accept": "application/json"}


async def pandadoc_create(conn: Connection, name: str, template_id: str, recipient: dict[str, Any], tokens: dict[str, Any], send: bool,
                          fetcher: Fetcher, subject: str | None = None, message: str | None = None) -> dict[str, Any]:
    """Create a document from a template. `send=True` can only work once PandaDoc has finished creating the document
    (status document.draft); it is created asynchronously, so we poll briefly and raise a clear error if it is not
    ready (the document still exists as a draft; a human can send it from PandaDoc)."""
    _, secrets = _ready(conn, "pandadoc")
    headers = _pandadoc_headers(secrets)
    email = str(recipient.get("email") or "").strip()
    if not email or not template_id:
        raise ValueError("proposal.create needs a template_id and a recipient email")
    person = {"email": email, "first_name": recipient.get("first_name") or "", "last_name": recipient.get("last_name") or "",
              "role": recipient.get("role") or "Client"}
    payload = {"name": name[:200], "template_uuid": template_id, "recipients": [person],
               "tokens": [{"name": str(k), "value": str(v)} for k, v in (tokens or {}).items()]}
    if recipient.get("company"):
        payload["tokens"].append({"name": "Client.Company", "value": str(recipient["company"])})
    created = _check(await _send(fetcher, "POST", api_url(conn, "/public/v1/documents", PANDADOC_BASE), log=(conn, "proposal.create"),
                                 headers=headers, content=json.dumps(payload).encode()), "PandaDoc")
    doc_id = str((created or {}).get("id") or "")
    if not doc_id:
        raise DeliveryError("PandaDoc did not return a document id")
    status = str((created or {}).get("status") or "document.uploaded")
    if send:
        for _ in range(5):
            if status == "document.draft":
                break
            await asyncio.sleep(PANDADOC_POLL_S)
            got = _check(await _send(fetcher, "GET", api_url(conn, f"/public/v1/documents/{quote(doc_id)}", PANDADOC_BASE), headers=headers), "PandaDoc")
            status = str((got or {}).get("status") or status)
        if status != "document.draft":
            raise DeliveryError(f"PandaDoc document {doc_id} is not ready to send yet (status {status}); it was created as a draft and "
                                "can be sent from PandaDoc or by running the step again")
        sent = _check(await _send(fetcher, "POST", api_url(conn, f"/public/v1/documents/{quote(doc_id)}/send", PANDADOC_BASE),
                                  log=(conn, "proposal.send"), headers=headers,
                                  content=json.dumps({"subject": subject or name[:100], "message": message or "Please review the attached proposal.",
                                                      "silent": False}).encode()), "PandaDoc")
        status = str((sent or {}).get("status") or "document.sent")
    return {"document_id": doc_id, "status": status, "url": f"https://app.pandadoc.com/a/#/documents/{doc_id}"}


async def pandadoc_ping(conn: Connection, fetcher: Fetcher) -> str:
    _, secrets = _ready(conn, "pandadoc")
    _check(await _send(fetcher, "GET", api_url(conn, "/public/v1/templates?count=1", PANDADOC_BASE), headers=_pandadoc_headers(secrets)), "PandaDoc")
    return "PandaDoc accepted the API key (read-only template list)"


# ---------------------------------------------------------------- connection tests for the Maps providers
async def maps_ping(conn: Connection, fetcher: Fetcher) -> str:
    if conn.kind == "serpapi":
        _, secrets = _ready(conn, "serpapi")
        data = _check(await _send(fetcher, "GET", _fixed(conn, f"{SERPAPI_ACCOUNT_URL}?api_key={quote(secrets['api_key'])}")), "SerpApi")
        left = (data or {}).get("total_searches_left") if isinstance(data, dict) else None
        return "SerpApi account is valid" + (f" ({left} searches left)" if left is not None else "")
    if conn.kind == "google_places":
        _, secrets = _ready(conn, "google_places")  # the only Places check is one tiny, ID-only search (the cheapest billable call)
        _check(await _send(fetcher, "POST", _fixed(conn, PLACES_URL), json_body={"textQuery": "coffee", "pageSize": 1},
                           headers={"X-Goog-Api-Key": secrets["api_key"], "X-Goog-FieldMask": "places.id"}), "Google Places")
        return "Google Places accepted the API key (one ID-only test search)"
    cfg, secrets = _ready(conn, "apify")
    _check(await _send(fetcher, "GET", _fixed(conn, f"{APIFY_BASE}/v2/users/me"), headers={"Authorization": f"Bearer {secrets['api_token']}"}), "Apify")
    return f"Apify token is valid (actor {cfg.get('actor_id') or DEFAULT_ACTOR})"


# ---------------------------------------------------------------- OpenStreetMap (free, no key)
async def osm_places_search(query: str, region: str, limit: int, fetcher: Fetcher) -> dict[str, Any]:
    """Free Maps search: 'dental clinics in Pune' through the public Overpass API (OpenStreetMap data, ODbL). Same result
    shape as places_search. One request per call; the host is fixed (nothing else is contacted)."""
    from aentazo.leads.osm import OVERPASS_URL, overpass_query, parse_query, places_from, tags_for

    limit = max(1, min(int(limit or 10), 100))
    category, where = parse_query(query, region)
    if not where:
        raise DeliveryError("OpenStreetMap search needs a place: write the search as 'dental clinics in Pune'")
    ql = overpass_query(where, tags_for(category), category, limit * 3)
    if not ql:
        return {"results": [], "provider": "openstreetmap"}
    resp = await _send(fetcher, "POST", OVERPASS_URL, data={"data": ql}, headers={"Accept": "application/json"}, timeout_s=60.0)
    data = _check(resp, "OpenStreetMap (Overpass)")
    elements = data.get("elements") if isinstance(data, dict) else None
    return {"results": places_from(elements or [], limit), "provider": "openstreetmap"}
