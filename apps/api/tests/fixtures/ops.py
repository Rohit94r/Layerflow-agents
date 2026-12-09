"""Mocked websites for the collect / deliver / leads / client-desk agents (test fixtures only — never product data).

  provider.example.com   a small WordPress college-guidance site for the onboarding agent: sitemap, RSS feed, pages
                         mentioning Pune / Mumbai / Nagpur, B.Tech and MBA, fees, placements and entrance exams
  leads.example.com      a public coaching directory: listing cards with mailto/tel links, an organisation page with
                         schema.org JSON-LD (the same institute again), a page with contacts in its text, and a
                         /private page that robots.txt disallows
  live.example.com       a client website that receives the signed content.published webhook (POST /hook) and then
                         serves the published page from what it received; /static/match and /static/mismatch are fixed
                         pages for the live checker
  saas.example.com       a product (SaaS) website: features, pricing, sign in, no cities or courses as its subject (one
                         passing mention of Pune), for the Business Understanding agent
  news.google.com        search results, only for queries containing "leadsfixture" (other modules may serve the rest);
                         "evergreenfixture" answers only a one-year search (when:365d)
"""

from __future__ import annotations

import json
from html import escape

import httpx

PROVIDER = "https://provider.example.com"
SAAS = "https://saas.example.com"
LEADS = "https://leads.example.com"
LIVE = "https://live.example.com"
HERO = "https://img.example.com/hero.png"

# ---------------------------------------------------------------- saas.example.com (business understanding)
SAAS_SITEMAP = f"""<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>{SAAS}/</loc></url><url><loc>{SAAS}/features</loc></url><url><loc>{SAAS}/pricing</loc></url></urlset>"""
SAAS_HOME = """<html><head><title>Postly · Write once, publish everywhere</title>
<meta name="description" content="Turn ideas and documents into accurate posts for LinkedIn, X and Instagram. Schedule and publish through official APIs.">
<script id="__NEXT_DATA__" type="application/json">{}</script></head><body>
<nav><a href="/features">Features</a> <a href="/pricing">Pricing</a> <a href="/login">Sign in</a> <a href="/signup">Get started</a></nav>
<h1>Write your idea once, publish to every social channel</h1>
<p>Postly turns rough notes and documents into accurate social media posts for LinkedIn, X and Instagram. Schedule social
media posts, publish through official APIs and keep your brand voice in every draft. Built for marketing teams and founders
who publish daily. Our team started in Pune and now works with customers worldwide.</p>
<h2>Social media scheduling for busy teams</h2>
<p>Social media scheduling with a reliable queue: every channel is its own job, so one failure never blocks the rest.
Get started free and connect LinkedIn in a minute. Free trial, no card needed.</p>
<h2>Fact-checked AI writing</h2>
<p>Upload PDFs and reports; fact-checked AI writing keeps every claim tied to your source. Brand voice memory makes every
social media post sound like you.</p>
</body></html>"""
SAAS_FEATURES = """<html><head><title>Features · Postly</title></head><body><h1>Features</h1>
<h2>Social media scheduling</h2><p>Per-channel social media scheduling with retries and a calendar view. Integrations with
LinkedIn, X, Instagram and WordPress. A dashboard shows every scheduled post. API access for developers.</p>
<h2>Brand voice memory</h2><p>Save your audience, tone and sample posts once; brand voice memory shapes every draft.</p></body></html>"""
SAAS_PRICING = """<html><head><title>Pricing · Postly</title></head><body><h1>Simple pricing</h1>
<p>Starter $12 per month. Team $49 per month with unlimited social media scheduling. Start your free trial. Sign in to upgrade.</p>
<h2>Frequently asked questions</h2><p>Can I cancel any time? Yes. Do you offer a free trial? Yes, 14 days.</p></body></html>"""

# ---------------------------------------------------------------- provider.example.com (onboarding)
PROVIDER_HOME = f"""<html><head><title>Provider Colleges | Admissions guidance in Pune and Mumbai</title>
<meta property="og:site_name" content="Provider Colleges">
<meta name="description" content="Trusted, friendly admissions guidance for students and parents in Pune and Mumbai.">
<link rel="alternate" type="application/rss+xml" title="News" href="/feed.xml">
<link rel="stylesheet" href="/wp-content/themes/provider/style.css">
</head><body>
<h1>Find your college in Pune and Mumbai</h1>
<p>Provider Colleges is a trusted and friendly guide for students and parents who are choosing B.Tech and MBA programmes
in Pune and Mumbai. Our counsellors explain every option in plain words, compare campuses honestly and help families
plan the admission calendar without stress.</p>
<p>Total fees: ₹ 2,50,000 per year for the most popular B.Tech programme. Placement rate 91% last year.</p>
<p>We answer every question from students and parents personally and keep our guidance transparent and helpful.</p>
<a href="/courses">Courses</a> <a href="/contact">Contact</a> <a href="/private/admin">Admin</a>
</body></html>"""

PROVIDER_COURSES = """<html><head><title>Courses | Provider Colleges</title></head><body>
<h1>Programmes we guide students into</h1>
<p>B.Tech in Computer Science, Mechanical and Electronics at partner campuses in Pune, Mumbai and Nagpur.</p>
<p>MBA with specialisations in finance and marketing. Admission through JEE Main and CAT scores.</p>
<p>Our team helps with forms, deadlines and campus visits for every programme listed on this page.</p>
<p>Every family gets a written plan with the documents to collect, the dates to remember and the questions to ask
during each campus visit, so that nothing is left to the last week before the admission window closes.</p>
<p>We review the plan together after every result, adjust the shortlist and keep the family informed by phone and
email until the student has joined the campus that suits them best.</p>
</body></html>"""

PROVIDER_CONTACT = """<html><head><title>Contact | Provider Colleges</title></head><body>
<h1>Contact us</h1>
<p>Visit our Pune office from Monday to Saturday, or write to admissions@provider.example and we reply within a day.</p>
</body></html>"""

PROVIDER_SITEMAP = ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    f"<url><loc>{PROVIDER}/</loc></url><url><loc>{PROVIDER}/courses</loc></url>"
                    f"<url><loc>{PROVIDER}/contact</loc></url></urlset>")

PROVIDER_FEED = f"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Provider Colleges news</title>
<item><title>Admission calendar for B.Tech in Pune is out</title><link>{PROVIDER}/news/btech-calendar</link>
<description>The admission calendar for B.Tech programmes in Pune has been published.</description></item>
<item><title>Admission calendar for B.Tech in Pune is out (again)</title><link>{PROVIDER}/news/btech-calendar?utm_source=rss</link>
<description>Same story, tracking link.</description></item>
<item><title>MBA scholarship deadline extended</title><link>{PROVIDER}/news/mba-scholarship</link>
<description>The MBA scholarship deadline was extended by two weeks.</description></item>
</channel></rss>"""

# ---------------------------------------------------------------- leads.example.com (lead finder)
LEADS_DIRECTORY = """<html><head><title>Coaching directory Pune</title></head><body>
<h1>Coaching institutes in Pune</h1>
<div class="listing"><h3>Alpha Coaching</h3><a href="mailto:info@alphacoaching.example">Email</a>
  <a href="tel:+919876543210">Call</a></div>
<div class="listing"><h3>Gamma Tutors</h3><a href="mailto:gamma.tutors@gmail.com">Email</a> <a href="tel:9820011111">Call</a></div>
<p><a href="/org/alpha">Alpha Coaching profile</a> <a href="/org/beta">Beta Academy</a> <a href="/private/members">Members area</a></p>
</body></html>"""

LEADS_ALPHA = """<html><head><title>Alpha Coaching, Pune</title>
<script type="application/ld+json">{"@context": "https://schema.org", "@type": "EducationalOrganization", "name": "Alpha Coaching",
 "email": "info@alphacoaching.example", "telephone": "+91 98765 43210", "url": "https://alphacoaching.example",
 "address": {"@type": "PostalAddress", "addressLocality": "Pune"}}</script>
</head><body><h1>Alpha Coaching</h1><p>Entrance exam coaching in Pune since 2009.</p></body></html>"""

LEADS_BETA = """<html><head><title>Beta Academy</title><meta property="og:site_name" content="Beta Academy"></head><body>
<h1>Beta Academy</h1><p>Contact us: contact@betaacademy.example or call 020-25678900 on weekdays.</p></body></html>"""

LEADS_PRIVATE = "<html><body><h1>Members</h1><p>private@leaked.example 9811122233</p></body></html>"

GOOGLE_NEWS = f"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Search</title>
<item><title>Alpha Coaching opens a second centre - Pune Times</title><link>{LEADS}/org/alpha</link>
<description>Alpha Coaching opens a second centre in Pune.</description><source url="https://punetimes.example">Pune Times</source></item>
<item><title>Beta Academy announces scholarships - City Wire</title><link>{LEADS}/org/beta</link>
<description>Beta Academy announces scholarships.</description><source url="https://citywire.example">City Wire</source></item>
</channel></rss>"""

# ---------------------------------------------------------------- live.example.com (publisher + live checker)
PUBLISHED: dict[str, dict] = {}  # slug -> content payload received by the webhook
HOOK_INBOX: list[httpx.Request] = []

MATCH_SEO = {
    "title_tag": "B.Tech colleges in Pune: fees and placements",
    "meta_description": "Compare B.Tech colleges in Pune by fees, placement rates and entrance exams, with data from each campus.",
    "canonical_url": f"{LIVE}/static/match",
    "og": {"title": "B.Tech colleges in Pune: fees and placements",
           "description": "Compare B.Tech colleges in Pune by fees, placement rates and entrance exams, with data from each campus.",
           "image": HERO, "url": f"{LIVE}/static/match", "type": "article"},
    "json_ld": [{"@context": "https://schema.org", "@type": "Article", "headline": "B.Tech colleges in Pune"}],
}


def live_page(*, title: str, description: str, canonical: str, image: str | None, json_ld: object) -> str:
    blocks = json_ld if isinstance(json_ld, list) else [json_ld] if json_ld else []
    scripts = "".join(f'<script type="application/ld+json">{json.dumps(b)}</script>' for b in blocks)
    og_image = f'<meta property="og:image" content="{escape(image)}">' if image else ""
    return (f"<html><head><title>{escape(title)}</title><meta name=\"description\" content=\"{escape(description)}\">"
            f'<link rel="canonical" href="{escape(canonical)}">'
            f'<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(description)}">'
            f"{og_image}{scripts}</head><body><h1>{escape(title)}</h1><p>{escape(description)}</p></body></html>")


def _html(text: str, status: int = 200) -> httpx.Response:
    return httpx.Response(status, text=text, headers={"content-type": "text/html; charset=utf-8"})


def route(request: httpx.Request) -> httpx.Response | None:
    host, path, method = request.url.host, request.url.path, request.method
    if host == "saas.example.com":
        pages = {"/": SAAS_HOME, "/features": SAAS_FEATURES, "/pricing": SAAS_PRICING}
        if path == "/sitemap.xml":
            return httpx.Response(200, text=SAAS_SITEMAP, headers={"content-type": "application/xml"})
        if path in pages:
            return _html(pages[path])
        return _html("<html><body>Not found</body></html>", 404)
    if host == "provider.example.com":
        pages = {"/": PROVIDER_HOME, "/courses": PROVIDER_COURSES, "/contact": PROVIDER_CONTACT}
        if path == "/sitemap.xml":
            return httpx.Response(200, text=PROVIDER_SITEMAP, headers={"content-type": "application/xml"})
        if path == "/feed.xml":
            return httpx.Response(200, text=PROVIDER_FEED, headers={"content-type": "application/rss+xml"})
        if path in pages:
            return _html(pages[path])
        return _html("<html><body>Not found</body></html>", 404)
    if host == "leads.example.com":
        pages = {"/directory": LEADS_DIRECTORY, "/org/alpha": LEADS_ALPHA, "/org/beta": LEADS_BETA, "/private/members": LEADS_PRIVATE}
        if path in pages:
            return _html(pages[path])
        return _html("<html><body>Not found</body></html>", 404)
    if host == "live.example.com":
        if path == "/hook" and method == "POST":
            HOOK_INBOX.append(request)
            body = json.loads(request.content or b"{}")
            content = body.get("content") or {}
            slug = content.get("slug") or "untitled"
            PUBLISHED[slug] = content
            return httpx.Response(200, json={"ok": True, "url": f"{LIVE}/blog/{slug}"})
        if path.startswith("/blog/") and method == "GET":
            content = PUBLISHED.get(path.removeprefix("/blog/"))
            if content is None:
                return _html("<html><body>Not found</body></html>", 404)
            seo = content.get("seo") or {}
            return _html(live_page(title=seo.get("title_tag") or content.get("title") or "", description=seo.get("meta_description") or "",
                                   canonical=f"{LIVE}{path}", image=content.get("image_url"), json_ld=seo.get("json_ld")))
        if path == "/static/match":
            return _html(live_page(title=MATCH_SEO["title_tag"], description=MATCH_SEO["meta_description"], canonical=f"{LIVE}/static/match",
                                   image=HERO, json_ld=MATCH_SEO["json_ld"]))
        if path == "/static/mismatch":
            return _html(live_page(title="Old title nobody approved", description=MATCH_SEO["meta_description"],
                                   canonical=f"{LIVE}/static/mismatch", image=HERO, json_ld=[]))
        return _html("<html><body>Not found</body></html>", 404)
    if host == "news.google.com" and "evergreenfixture" in str(request.url.params.get("q") or ""):
        # Nothing this month, results only when the search looks back a year (url_collect widen_search).
        q = str(request.url.params.get("q") or "")
        body = GOOGLE_NEWS if "when:365d" in q else '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title></channel></rss>'
        return httpx.Response(200, text=body, headers={"content-type": "application/rss+xml"})
    if host == "news.google.com" and "leadsfixture" in str(request.url.params.get("q") or ""):
        return httpx.Response(200, text=GOOGLE_NEWS, headers={"content-type": "application/rss+xml"})
    return None
