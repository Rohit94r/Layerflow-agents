"""Mocked website for the SEO planning agents: collegeapplier.example.com (a small college portal with deliberate
problems: a noindex page, an image without alt, an invalid hreflang, a duplicate page, a 404 and a broken link)
and competitor.example.com (two pages with distinctive terms). Test fixtures only — never product data."""

from __future__ import annotations

import httpx

SITE = "https://collegeapplier.example.com"
LONG = ("Pune has a large number of engineering colleges with B.Tech programmes in computer science, mechanical and "
        "electronics, and students compare fees, placement records and entrance exam cut-offs before they apply. "
        "This page lists the colleges in the city with their fees, placement rates and the exams they accept, "
        "updated from the college data we maintain for every campus in our directory.")
HEAD = ('<meta name="description" content="Compare engineering colleges by fees, placements and entrance exams with verified '
        'data for every campus in our directory, updated every admission season.">')


def page(title: str, body: str, *, head: str = HEAD, canonical: str | None = None) -> str:
    canon = f'<link rel="canonical" href="{canonical}">' if canonical else ""
    return (f"<html><head><title>{title}</title>{head}{canon}"
            '<meta property="og:title" content="CollegeApplier"><meta property="og:description" content="Colleges">'
            '<script type="application/ld+json">{"@context":"https://schema.org","@type":"WebSite","name":"CollegeApplier"}</script>'
            f"</head><body>{body}</body></html>")


PAGES: dict[str, str] = {
    "/": page("CollegeApplier: compare colleges across India",
              "<h1>Find the right college</h1><p>CollegeApplier helps students compare colleges across Indian cities with fees, "
              "placements and admission details from the colleges themselves.</p>"
              '<a href="/btech-colleges">B.Tech colleges</a> <a href="/about">About us</a> <a href="/old-page">Old offers</a>',
              canonical=f"{SITE}/"),
    "/btech-colleges": page("B.Tech colleges in India by city and fees",
                            "<h1>B.Tech colleges in India</h1><p>Browse engineering colleges city by city with fees, placement "
                            "rates and accepted entrance exams for every campus we list.</p>"
                            '<a href="/btech-colleges-in-pune">B.Tech colleges in Pune</a> <a href="/">Home</a>',
                            canonical=f"{SITE}/btech-colleges"),
    "/btech-colleges-in-pune": page("B.Tech colleges in Pune: fees and placements",
                                    f"<h1>B.Tech colleges in Pune</h1><p>{LONG}</p>"
                                    '<a href="/btech-colleges">All B.Tech colleges</a>',
                                    canonical=f"{SITE}/btech-colleges-in-pune"),
    "/btech-colleges-in-pune-copy": page("B.Tech colleges in Pune: fees and placements 2",
                                         f"<h1>B.Tech colleges in Pune</h1><p>{LONG}</p>"
                                         '<a href="/btech-colleges">All B.Tech colleges</a>',
                                         canonical=f"{SITE}/btech-colleges-in-pune-copy"),
    "/btech-colleges-in-mumbai": page("B.Tech colleges in Mumbai: fees and placements",
                                      '<h1>B.Tech colleges in Mumbai</h1><p>Mumbai colleges with engineering programmes and their '
                                      'admission details for the coming academic year.</p><a href="/btech-colleges">All</a>',
                                      head=HEAD + '<meta name="robots" content="noindex, follow">',
                                      canonical=f"{SITE}/btech-colleges-in-mumbai"),
    "/about": ("<html><head><title>About CollegeApplier and the team behind it</title>"
               f'<link rel="canonical" href="{SITE}/about">'
               f'<link rel="alternate" hreflang="en-IN" href="{SITE}/about">'
               '<link rel="alternate" hreflang="english" href="/hi/about">'
               "</head><body><h1>About us</h1><p>We are a small team of former admission counsellors who help students choose "
               'colleges with real data.</p><img src="/img/team.png"><img src="/img/logo.png" alt="CollegeApplier logo">'
               '<a href="/">Home</a></body></html>'),
}
MISSING = {"/old-page"}

SITEMAP = ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           + "".join(f"<url><loc>{SITE}{p}</loc></url>" for p in [*PAGES, *sorted(MISSING)])
           + "</urlset>")

COMPETITOR = {
    "/a": "<html><body><h1>Engineering admissions</h1><p>Hostel facilities and scholarship test details. Hostel facilities are "
          "listed for every campus. The scholarship test happens in May. Hostel facilities matter to outstation students.</p></body></html>",
    "/b": "<html><body><h1>MBA admissions</h1><p>Lateral entry rules and scholarship test dates. The scholarship test is online. "
          "Lateral entry is open to diploma holders. Lateral entry seats are limited.</p></body></html>",
}


TOPICS = "https://topics.example.com"
TOPIC_ARTICLES = {
    "/pune-btech-placements": ("Btech colleges in Pune report stronger placements",
                               "Btech colleges in Pune reported that 87 percent of the 2026 batch received offers, up from 81 percent a "
                               "year earlier. The median package at the surveyed colleges in Pune rose to 7.2 lakh rupees. Students "
                               "choosing btech colleges in Pune now compare placement records before fees, admission officers said. "
                               "Twelve colleges shared their numbers for the survey."),
    "/pune-btech-fees": ("Fees at btech colleges in Pune rise for new batch",
                         "Fees at btech colleges in Pune went up by 6 percent for the new batch, according to the fee notices "
                         "published by the colleges. Private colleges in Pune now charge between 1.8 and 3.2 lakh rupees a year "
                         "for btech programmes. Scholarships cover 15 percent of seats at most colleges in the city."),
    "/mumbai-mba-fees": ("MBA fees in Mumbai rise for 2026 batch",
                         "MBA fees in Mumbai rose for the 2026 batch at most business schools in the city, the colleges said in "
                         "their admission notices. The increase was between 5 and 9 percent."),
}


def topic_feed(now_rfc822: str) -> str:
    items = "".join(f"<item><title>{t}</title><link>{TOPICS}{p}</link><description>{b[:140]}</description>"
                    f"<pubDate>{now_rfc822}</pubDate></item>" for p, (t, b) in TOPIC_ARTICLES.items())
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Education desk</title>{items}</channel></rss>'


def html_for(path: str) -> str:
    return PAGES[path]


def route(request: httpx.Request) -> httpx.Response | None:
    host, path = request.url.host, request.url.path
    if host == "collegeapplier.example.com":
        if path == "/sitemap.xml":
            return httpx.Response(200, text=SITEMAP, headers={"content-type": "application/xml"})
        if path in PAGES:
            return httpx.Response(200, text=PAGES[path], headers={"content-type": "text/html; charset=utf-8"})
        return httpx.Response(404, text="<html><body>Not found</body></html>", headers={"content-type": "text/html"})
    if host == "competitor.example.com" and path in COMPETITOR:
        return httpx.Response(200, text=COMPETITOR[path], headers={"content-type": "text/html; charset=utf-8"})
    if host == "topics.example.com":
        if path == "/feed.xml":
            from email.utils import format_datetime

            from aentazo.core.db import utcnow

            return httpx.Response(200, text=topic_feed(format_datetime(utcnow())), headers={"content-type": "application/rss+xml"})
        if path in TOPIC_ARTICLES:
            title, body = TOPIC_ARTICLES[path]
            paras = "".join(f"<p>{s.strip().rstrip('.')}.</p>" for s in body.split(". ") if s.strip())
            html = (f"<html><head><title>{title}</title></head><body><article><h1>{title}</h1>{paras}"
                    "<p>The education desk tracks admissions, fees and placements across Indian cities every week.</p>"
                    "</article></body></html>")
            return httpx.Response(200, text=html, headers={"content-type": "text/html; charset=utf-8"})
    return None
