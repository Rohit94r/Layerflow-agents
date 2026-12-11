"""Mocked host smileclinic.example.com: a dental clinic based in Pune with city pages. Test data only (fictional).

- /locations/pune: a good city page (LocalBusiness JSON-LD with the clinic's phone, map, breadcrumb, enough words)
- /locations/mumbai: a weak one (no city in the title, no schema, thin)
- /locations/nashik: the Pune text with the city swapped (doorway risk)
- the home page publishes the brand kit: theme colour, Google Font, logo, phone, email, address in Pune, Maharashtra
"""

from __future__ import annotations

import json

import httpx

HOST = "smileclinic.example.com"
SITE = f"https://{HOST}"
PHONE = "+91 20 5555 0101"

ORG = {"@context": "https://schema.org", "@type": "Dentist", "name": "Smile Clinic", "telephone": PHONE,
       "logo": f"{SITE}/img/smile-logo.png",
       "address": {"@type": "PostalAddress", "streetAddress": "12 FC Road", "addressLocality": "Pune", "addressRegion": "Maharashtra",
                   "postalCode": "411004", "addressCountry": "IN"},
       "geo": {"@type": "GeoCoordinates", "latitude": 18.52, "longitude": 73.84}}

LOCAL_TEXT = ("Our dental team treats families every day with check-ups, cleaning, fillings, root canal treatment, braces and "
              "teeth whitening. Every visit starts with a full examination and a clear written estimate before any work begins. "
              "We use digital x-rays that need far less radiation, and every instrument is sterilised in a class B autoclave. ") * 7


def _page(title: str, h1: str, body: str, *, meta: str = "", jsonld: list[dict] | None = None, extra_head: str = "") -> str:
    ld = "".join(f'<script type="application/ld+json">{json.dumps(b)}</script>' for b in jsonld or [])
    return (f"<html><head><title>{title}</title><meta name=\"description\" content=\"{meta}\">{extra_head}{ld}</head>"
            f"<body><header><a class=\"navbar-brand\" href=\"/\"><img src=\"/img/smile-logo.png\" alt=\"Smile Clinic\"></a></header>"
            f"<h1>{h1}</h1>{body}<footer>Call <a href=\"tel:{PHONE}\">{PHONE}</a> · "
            f"<a href=\"mailto:hello@smileclinic.example.com\">hello@smileclinic.example.com</a> · "
            f"<a href=\"https://www.instagram.com/smileclinic\">Instagram</a></footer></body></html>")


HOME_HEAD = ('<meta name="theme-color" content="#0e7490"><link href="https://fonts.googleapis.com/css2?family=Poppins:wght@600&display=swap" '
             'rel="stylesheet"><link rel="stylesheet" href="/static/site.css">')
PAGES = {
    "/": _page("Smile Clinic | Dental care in Pune", "Dental care for the whole family",
               "<p>Smile Clinic is a dental clinic in Pune.</p><figure><img src=\"/img/clinic-reception-pune.jpg\" alt=\"Smile Clinic reception\" "
               "width=\"1200\" height=\"800\"><figcaption>Our reception</figcaption></figure>",
               meta="Family dental clinic in Pune.", jsonld=[ORG], extra_head=HOME_HEAD),
    "/locations/pune": _page("Dentist in Pune | Smile Clinic", "Dentist in Pune",
                             f"<p>{LOCAL_TEXT} Our Pune clinic is on FC Road near Fergusson College.</p>"
                             "<iframe src=\"https://www.google.com/maps/embed?pb=pune\"></iframe>",
                             meta="Dentist in Pune on FC Road: check-ups, braces and root canal. Call today.",
                             jsonld=[ORG, {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": []},
                                     {"@context": "https://schema.org", "@type": "WebPage", "dateModified": "2026-11-02"}]),
    "/locations/mumbai": _page("Our clinics | Smile Clinic", "Visit us", "<p>We also see patients from Mumbai on Saturdays.</p>"),
    "/locations/nashik": _page("Dentist in Nashik | Smile Clinic", "Dentist in Nashik",
                               f"<p>{LOCAL_TEXT} Our Nashik clinic is on FC Road near Fergusson College.</p>",
                               meta="Dentist in Nashik: check-ups, braces and root canal."),
    "/about": _page("About Smile Clinic", "About us", "<p>Founded in 2012.</p>"),
}
CSS = ":root{--brand-primary:#0e7490;--accent-color:#f59e0b}h1,h2{font-family:'Poppins',sans-serif}body{font-family:Inter,sans-serif;color:#333}"
SITEMAP = ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           + "".join(f"<url><loc>{SITE}{p}</loc></url>" for p in PAGES) + "</urlset>")


def route(request: httpx.Request) -> httpx.Response | None:
    if request.url.host != HOST:
        return None
    path = request.url.path
    if path == "/robots.txt":
        return httpx.Response(200, text=f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n", headers={"content-type": "text/plain"})
    if path == "/sitemap.xml":
        return httpx.Response(200, text=SITEMAP, headers={"content-type": "application/xml"})
    if path == "/static/site.css":
        return httpx.Response(200, text=CSS, headers={"content-type": "text/css"})
    if path in PAGES:
        return httpx.Response(200, text=PAGES[path], headers={"content-type": "text/html; charset=utf-8"})
    return httpx.Response(404, text="not found", headers={"content-type": "text/html"})
