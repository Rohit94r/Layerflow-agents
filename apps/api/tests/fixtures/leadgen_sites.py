"""Mocked websites for the lead source / enrichment tests (test fixtures only, never product data).

  directory.leadgen.example   a public business directory: BrightPath Consulting (email + phone + website link), Quiet Co
                              (phone + website link), a link to its /listings/page2 and a /private/ page robots.txt disallows
  brightpath.example          a company site: home page with schema.org Organization JSON-LD (industry, numberOfEmployees as a
                              range, sameAs with a LinkedIn COMPANY page and a personal /in/ profile), /contact with mailto: and
                              tel: links, /team and /about
  quietco.example             a company site that states no facts at all (no JSON-LD, no contact details)
  downco.example              a site that is down (every page answers 503)
  ridgeline-dental.example    a clinic site (the website of the first Maps fixture business) with one published mailbox
"""

from __future__ import annotations

import httpx

DIRECTORY = "https://directory.leadgen.example"
BRIGHTPATH = "https://brightpath.example"
QUIETCO = "https://quietco.example"
DOWNCO = "https://downco.example"
RIDGELINE = "https://ridgeline-dental.example"

DIRECTORY_HOME = f"""<html><head><title>Consulting directory Pune</title></head><body><h1>Consultancies in Pune</h1>
<div class="listing"><h3>BrightPath Consulting</h3><a href="mailto:hello@brightpath.example">Email</a>
  <a href="tel:9820022222">Call</a> <a href="{BRIGHTPATH}">Website</a></div>
<div class="listing"><h3>Quiet Co</h3><a href="tel:+91 98200 33333">Call</a> <a href="{QUIETCO}">Website</a></div>
<p><a href="/private/members">Members</a></p></body></html>"""
DIRECTORY_PRIVATE = "<html><body><h1>Members</h1><p>secret@leaked-leadgen.example 9811100000</p></body></html>"

BRIGHTPATH_HOME = f"""<html><head><title>BrightPath Consulting</title>
<script type="application/ld+json">{{"@context": "https://schema.org", "@type": "Organization", "name": "BrightPath Consulting",
 "url": "{BRIGHTPATH}", "industry": "Management consulting", "numberOfEmployees": {{"@type": "QuantitativeValue", "minValue": 11, "maxValue": 50}},
 "address": {{"@type": "PostalAddress", "addressLocality": "Pune"}},
 "sameAs": ["https://www.facebook.com/brightpath", "https://www.linkedin.com/in/some-founder", "https://www.linkedin.com/company/brightpath-consulting"]}}</script>
</head><body><h1>BrightPath Consulting</h1><p>We help Pune manufacturers plan their growth.</p>
<a href="/contact">Contact</a> <a href="/about">About</a> <a href="/team">Team</a> <a href="/private/area">Clients</a></body></html>"""
BRIGHTPATH_CONTACT = """<html><head><title>Contact</title></head><body><h1>Contact</h1>
<p>Write to <a href="mailto:hello@brightpath.example">hello@brightpath.example</a> or call <a href="tel:+91 20 5550 0199">020 5550 0199</a>.</p>
<p><a href="mailto:noreply@brightpath.example">noreply</a></p></body></html>"""
BRIGHTPATH_ABOUT = "<html><body><h1>About</h1><p>Founded in 2012. Reach the founder on linkedin.</p></body></html>"

QUIETCO_HOME = "<html><head><title>Quiet Co</title></head><body><h1>Quiet Co</h1><p>We keep things quiet.</p></body></html>"
RIDGELINE_HOME = """<html><head><title>Ridgeline Dental Studio</title></head><body><h1>Ridgeline Dental Studio</h1>
<p>Book a visit: <a href="mailto:hello@ridgeline-dental.example">hello@ridgeline-dental.example</a></p></body></html>"""


def _html(text: str, status: int = 200) -> httpx.Response:
    return httpx.Response(status, text=text, headers={"content-type": "text/html; charset=utf-8"})


def route(request: httpx.Request) -> httpx.Response | None:
    host, path = request.url.host, request.url.path
    if host == "directory.leadgen.example":
        pages = {"/": DIRECTORY_HOME, "/directory": DIRECTORY_HOME, "/private/members": DIRECTORY_PRIVATE}
        return _html(pages[path]) if path in pages else _html("not found", 404)
    if host == "brightpath.example":
        pages = {"/": BRIGHTPATH_HOME, "/contact": BRIGHTPATH_CONTACT, "/about": BRIGHTPATH_ABOUT}
        return _html(pages[path]) if path in pages else _html("not found", 404)
    if host == "quietco.example":
        return _html(QUIETCO_HOME) if path in ("/", "") else _html("not found", 404)
    if host == "downco.example":
        return _html("service unavailable", 503)
    if host == "ridgeline-dental.example":
        return _html(RIDGELINE_HOME) if path in ("/", "") else _html("not found", 404)
    return None
