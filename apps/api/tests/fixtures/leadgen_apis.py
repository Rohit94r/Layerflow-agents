"""Mocked lead-generation provider APIs (test fixtures only, never product data).

  api.instantly.ai       campaigns + leads (Bearer key "instantly-test-key"); requests recorded in INSTANTLY_INBOX
  api.pandadoc.com       documents + send (Authorization "API-Key pandadoc-test-key"); requests recorded in PANDADOC_INBOX
  serpapi.com            Google Maps engine + /account; api key "serp-test-key"; records in MAPS_INBOX
  places.googleapis.com  Places API (New) Text Search; key "places-test-key"; records in MAPS_INBOX
  api.apify.com          run-sync-get-dataset-items + /v2/users/me; token "apify-test-token"; records in MAPS_INBOX

A search whose query contains "leadfixture" returns two businesses on *.example domains; any other query returns no
results. Ids are deterministic (camp-1, doc-1 ...). Tests read the inboxes (lists of httpx.Request) and clear them first.
"""

from __future__ import annotations

import json

import httpx

INSTANTLY_INBOX: list[httpx.Request] = []
PANDADOC_INBOX: list[httpx.Request] = []
MAPS_INBOX: list[httpx.Request] = []
PANDADOC_NEVER_READY: list[bool] = [False]  # tests flip [0] to model a document that stays in processing
PANDADOC_STATE: dict[str, int] = {}  # document id -> number of status reads, to model asynchronous creation
BUSINESSES = [
    {"name": "Ridgeline Dental Studio", "address": "12 Hill Road, Pune 411001", "phone": "+91 20 5550 0101",
     "website": "https://ridgeline-dental.example", "rating": 4.6, "reviews": 128, "category": "Dentist", "place_id": "fixture-place-1"},
    {"name": "Harbor Physio Clinic", "address": "4 Dock Street, Pune 411002", "phone": "+91 20 5550 0102",
     "website": "https://harbor-physio.example", "rating": 4.3, "reviews": 57, "category": "Physical therapist", "place_id": "fixture-place-2"},
]


def _json(request: httpx.Request) -> dict:
    try:
        return json.loads(request.content or b"{}")
    except ValueError:
        return {}


def _wanted(text: str) -> bool:
    return "leadfixture" in (text or "").lower()


def route(request: httpx.Request) -> httpx.Response | None:
    host, path = request.url.host, request.url.path
    if host == "api.instantly.ai":
        auth_ok = request.headers.get("authorization") == "Bearer instantly-test-key"
        INSTANTLY_INBOX.append(request)
        if not auth_ok:
            return httpx.Response(401, json={"message": "Invalid API key"})
        if request.method == "GET" and path == "/api/v2/campaigns":
            return httpx.Response(200, json={"items": []})
        if request.method == "POST" and path == "/api/v2/campaigns":
            return httpx.Response(200, json={"id": "camp-1", "name": _json(request).get("name"), "status": 0})
        if request.method == "POST" and path == "/api/v2/leads":
            return httpx.Response(200, json={"id": f"lead-{len(INSTANTLY_INBOX)}", "email": _json(request).get("email")})
        if request.method == "POST" and path.endswith("/activate"):
            return httpx.Response(200, json={"id": path.split("/")[-2], "status": 1})
        return httpx.Response(404, json={"message": "not found"})
    if host == "api.pandadoc.com":
        PANDADOC_INBOX.append(request)
        if request.headers.get("authorization") != "API-Key pandadoc-test-key":
            return httpx.Response(401, json={"detail": "Authentication credentials were not provided."})
        if request.method == "GET" and path == "/public/v1/templates":
            return httpx.Response(200, json={"results": []})
        if request.method == "POST" and path == "/public/v1/documents":
            PANDADOC_STATE["doc-1"] = 0
            return httpx.Response(201, json={"id": "doc-1", "name": _json(request).get("name"), "status": "document.uploaded"})
        if request.method == "GET" and path == "/public/v1/documents/doc-1":
            PANDADOC_STATE["doc-1"] += 1
            return httpx.Response(200, json={"id": "doc-1", "status": "document.draft" if PANDADOC_STATE["doc-1"] >= 2 and not PANDADOC_NEVER_READY[0] else "document.uploaded"})
        if request.method == "POST" and path == "/public/v1/documents/doc-1/send":
            return httpx.Response(200, json={"id": "doc-1", "status": "document.sent"})
        return httpx.Response(404, json={"detail": "not found"})
    if host == "serpapi.com":
        MAPS_INBOX.append(request)
        q = request.url.params
        if q.get("api_key") != "serp-test-key":
            return httpx.Response(401, json={"error": "Invalid API key."})
        if path == "/account":
            return httpx.Response(200, json={"total_searches_left": 99})
        if path == "/search.json":
            if not _wanted(q.get("q", "")):
                return httpx.Response(200, json={"error": "Google Maps hasn't returned any results for this query."})
            return httpx.Response(200, json={"local_results": [
                {"title": b["name"], "address": b["address"], "phone": b["phone"], "website": b["website"], "rating": b["rating"],
                 "reviews": b["reviews"], "type": b["category"], "place_id": b["place_id"]} for b in BUSINESSES]})
    if host == "places.googleapis.com" and path == "/v1/places:searchText":
        MAPS_INBOX.append(request)
        if request.headers.get("x-goog-api-key") != "places-test-key":
            return httpx.Response(403, json={"error": {"message": "API key not valid"}})
        if not _wanted(_json(request).get("textQuery", "")) and _json(request).get("textQuery") != "coffee":
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"places": [
            {"id": b["place_id"], "displayName": {"text": b["name"]}, "formattedAddress": b["address"], "nationalPhoneNumber": b["phone"],
             "websiteUri": b["website"], "googleMapsUri": f"https://maps.google.example/?cid={b['place_id']}", "rating": b["rating"],
             "userRatingCount": b["reviews"], "primaryTypeDisplayName": {"text": b["category"]}} for b in BUSINESSES]})
    if host == "api.apify.com":
        MAPS_INBOX.append(request)
        if request.headers.get("authorization") != "Bearer apify-test-token":
            return httpx.Response(401, json={"error": {"message": "User was not found or authentication token is not valid"}})
        if path == "/v2/users/me":
            return httpx.Response(200, json={"data": {"username": "fixture"}})
        if path.endswith("/run-sync-get-dataset-items"):
            terms = _json(request).get("searchStringsArray") or [""]
            if not _wanted(terms[0]):
                return httpx.Response(201, json=[])
            return httpx.Response(201, json=[
                {"title": b["name"], "address": b["address"], "phone": b["phone"], "website": b["website"],
                 "url": f"https://maps.google.example/?cid={b['place_id']}", "totalScore": b["rating"], "reviewsCount": b["reviews"],
                 "categoryName": b["category"], "placeId": b["place_id"]} for b in BUSINESSES])
    return None
