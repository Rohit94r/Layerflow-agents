"""Mocked OpenStreetMap Overpass API for the free Maps finder tests (test fixtures only, never product data).

  overpass-api.de   POST /api/interpreter  answers by the area named in the query:
    Pune     three dentists (one with phone + website + email, one with phone only, one with nothing: dropped) and a duplicate id
    Nowhere  no elements
    Busy     HTTP 429 (rate limited)
"""

from __future__ import annotations

import re

import httpx

OVERPASS_CALLS: list[str] = []

PUNE = [
    {"type": "node", "id": 101, "tags": {"name": "Ridgeline Dental Studio", "amenity": "dentist", "phone": "+91 98200 44444",
                                          "website": "https://ridgeline-dental.example", "email": "hello@ridgeline-dental.example",
                                          "addr:street": "FC Road", "addr:city": "Pune"}},
    {"type": "node", "id": 102, "tags": {"name": "Smile Corner Clinic", "amenity": "dentist", "contact:phone": "+91 98200 55555"}},
    {"type": "way", "id": 103, "center": {"lat": 18.5, "lon": 73.8}, "tags": {"name": "Nameless Listing", "amenity": "dentist"}},
    {"type": "node", "id": 101, "tags": {"name": "Ridgeline Dental Studio", "amenity": "dentist", "phone": "+91 98200 44444"}},
]


def route(request: httpx.Request) -> httpx.Response | None:
    if request.url.host != "overpass-api.de" or request.method != "POST":
        return None
    body = request.content.decode("utf-8", "ignore")
    OVERPASS_CALLS.append(body)
    from urllib.parse import unquote_plus

    q = unquote_plus(body)
    m = re.search(r'area\[name="([^"]+)"\]', q)
    area = m.group(1) if m else ""
    if area == "Busy":
        return httpx.Response(429, text="rate limited")
    elements = PUNE if area == "Pune" else []
    return httpx.Response(200, json={"elements": elements}, headers={"content-type": "application/json"})
