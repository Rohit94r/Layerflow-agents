"""Mocked website for the Local Facts Builder: facts.example.com, a small college portal whose pages state real facts
for Pune (fees, placement, NIRF, exams) and a Mumbai page that states none. Test fixtures only, never product data."""

from __future__ import annotations

import httpx

SITE = "https://facts.example.com"
PAGES = {
    "/": "<html><head><title>Facts College Portal</title></head><body><h1>Colleges</h1><a href='/btech-colleges-in-pune'>Pune</a> "
         "<a href='/btech-colleges-in-mumbai'>Mumbai</a></body></html>",
    "/btech-colleges-in-pune": (
        "<html><head><title>B.Tech colleges in Pune</title></head><body><h1>B.Tech colleges in Pune</h1>"
        "<p>Engineering colleges in Pune offer B.Tech programmes in computer science and mechanical engineering. "
        "The total B.Tech fees are Rs. 1,80,000 per year at the leading Pune campus. Placement rate of 87% was reported "
        "for the 2026 batch. The college is ranked NIRF 24 in engineering. Admission is through JEE Main and MHT-CET scores, "
        "and the counselling rounds run every summer for students who apply on time.</p></body></html>"),
    "/btech-colleges-in-mumbai": (
        "<html><head><title>B.Tech colleges in Mumbai</title></head><body><h1>B.Tech colleges in Mumbai</h1>"
        "<p>Mumbai has many colleges for engineering students who want to study in a large metropolitan city with plenty of "
        "industry nearby, long commutes and a busy campus life. Visit the college websites for details.</p></body></html>"),
}


def route(request: httpx.Request) -> httpx.Response | None:
    if request.url.host != "facts.example.com":
        return None
    path = request.url.path
    if path == "/robots.txt":
        return httpx.Response(200, text=f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n", headers={"content-type": "text/plain"})
    if path == "/sitemap.xml":
        urls = "".join(f"<url><loc>{SITE}{p}</loc></url>" for p in PAGES)
        return httpx.Response(200, text=f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
                              headers={"content-type": "application/xml"})
    if path in PAGES:
        return httpx.Response(200, text=PAGES[path], headers={"content-type": "text/html; charset=utf-8"})
    return httpx.Response(404, text="not found", headers={"content-type": "text/html"})
