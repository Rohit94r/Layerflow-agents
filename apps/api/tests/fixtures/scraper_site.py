"""Mocked websites for the Web Scraper Room and the Image Room (test fixtures only, never product data).

  shop.scraper.example.com        a small shop: robots.txt (Disallow /private), sitemap, a paginated product list, product pages with
                                  JSON-LD, a page whose price a test can change (STATE), a page that disappears (STATE["gone"])
  blog.rival.example.com          a competitor blog: RSS feed + sitemap with post-like and other URLs, post pages with dates
  imgsite.example.com             a site with deliberately imperfect images (+ cdn.imgsite.example.com); HEAD/GET on image files
"""

from __future__ import annotations

import io
from datetime import timedelta

import httpx
from PIL import Image

SHOP = "https://shop.scraper.example.com"
RIVAL = "https://blog.rival.example.com"
IMG = "https://imgsite.example.com"
CDN = "https://cdn.imgsite.example.com"  # a subdomain of the site: counts as the site's own
STOCK = "https://photos.thirdparty.example.net"  # somebody else's server

STATE: dict = {"price": "₹1,999", "gone": False, "extra_post": False}


def reset() -> None:
    STATE.update(price="₹1,999", gone=False, extra_post=False)


def _html(body: str, head: str = "") -> httpx.Response:
    return httpx.Response(200, text=f"<html><head>{head}</head><body>{body}</body></html>", headers={"content-type": "text/html; charset=utf-8"})


PROSE = ("This page describes the product range in plain words so that visitors can compare sizes, materials, delivery times and "
         "returns before they buy anything from the shop, and it is updated by the team whenever the catalogue changes.")


def shop(path: str, query: str) -> httpx.Response:
    if path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nDisallow: /private\nSitemap: https://shop.scraper.example.com/sitemap.xml\n",
                              headers={"content-type": "text/plain"})
    if path == "/sitemap.xml":
        urls = "".join(f"<url><loc>{SHOP}{p}</loc></url>" for p in ("/", "/products", "/product/1", "/product/2", "/about"))
        return httpx.Response(200, text=f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
                              headers={"content-type": "application/xml"})
    if path == "/":
        return _html(f'<h1>Scraper Shop</h1><p>{PROSE}</p><a href="/products">Products</a> <a href="/about">About</a> '
                     '<a href="/private/admin">Admin</a> <a href="https://other.example.org/x">Elsewhere</a>', "<title>Scraper Shop</title>")
    if path == "/products":
        page2 = "page=2" in query
        cards = ("".join(f'<div class="card"><a class="name" href="/product/{i}">Product {i}</a><span class="price">₹{i}99</span></div>'
                         for i in ((3, 4) if page2 else (1, 2))))
        nxt = "" if page2 else f'<a rel="next" href="{SHOP}/products?page=2">Next</a>'
        return _html(f'<h1>Products</h1><p>{PROSE}</p>{cards}{nxt}', "<title>Products | Scraper Shop</title>")
    if path in ("/product/1", "/product/2", "/product/3", "/product/4"):
        n = path[-1]
        if n == "2" and STATE["gone"]:
            return httpx.Response(404, text="<html><body>Gone</body></html>", headers={"content-type": "text/html"})
        price = STATE["price"] if n == "1" else f"₹{n}99"
        amount = price.replace("₹", "").replace(",", "")
        ld = ('{"@context":"https://schema.org","@type":"Product","name":"Product ' + n + '","brand":{"@type":"Brand","name":"Acme"},'
              '"offers":{"@type":"Offer","price":"' + amount + '","priceCurrency":"INR"}}')
        return _html(f'<h1>Product {n}</h1><p class="sku">SKU-{n}00</p><p class="price">{price}</p><p>{PROSE}</p>',
                     f'<title>Product {n} | Scraper Shop</title><script type="application/ld+json">{ld}</script>')
    if path == "/about":
        return _html(f"<h1>About the shop</h1><p>{PROSE}</p>", "<title>About | Scraper Shop</title>")
    if path.startswith("/private"):
        return _html("<h1>Private</h1>", "<title>Private</title>")
    return httpx.Response(404, text="<html><body>Not found</body></html>", headers={"content-type": "text/html"})


POSTS = {"/blog/winter-admissions-guide": ("Winter admissions guide | Rival", "2026-12-06"),
         "/blog/scholarship-checklist": ("Scholarship checklist for 2027 | Rival", "2026-12-07")}


def rival(path: str) -> httpx.Response:
    if path == "/feed.xml":
        from email.utils import format_datetime

        from aentazo.core.db import utcnow

        stamp = format_datetime(utcnow() - timedelta(days=2))
        items = "".join(f"<item><title>{t}</title><link>{RIVAL}{p}</link><pubDate>{stamp}</pubDate></item>" for p, (t, _d) in POSTS.items())
        if STATE["extra_post"]:
            items += f"<item><title>Hostel fees explained | Rival</title><link>{RIVAL}/blog/hostel-fees</link><pubDate>{stamp}</pubDate></item>"
        return httpx.Response(200, text=f'<?xml version="1.0"?><rss version="2.0"><channel><title>Rival</title>{items}</channel></rss>',
                              headers={"content-type": "application/rss+xml"})
    if path == "/":
        return _html("<h1>Rival</h1>", '<title>Rival</title><link rel="alternate" type="application/rss+xml" href="/feed.xml">')
    if path == "/sitemap.xml":
        urls = [*POSTS, "/blog/old-sitemap-only-post", "/pricing", "/about"]
        body = "".join(f"<url><loc>{RIVAL}{p}</loc></url>" for p in urls)
        return httpx.Response(200, text=f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>',
                              headers={"content-type": "application/xml"})
    if path == "/blog/old-sitemap-only-post":
        return _html("<h1>Old sitemap only post</h1>", '<title>Old sitemap only post | Rival</title>'
                     '<meta property="article:published_time" content="2024-01-05T00:00:00Z">')
    return httpx.Response(404, text="<html><body>Not found</body></html>", headers={"content-type": "text/html"})


def _png(color: tuple[int, int, int]) -> bytes:
    import random

    rnd = random.Random(repr(color))  # a distinct, repeatable pattern per colour (solid images all hash alike)
    img = Image.new("RGB", (64, 64))
    img.putdata([tuple(rnd.randrange(256) for _ in range(3)) for _ in range(64 * 64)])
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# path -> (content type, advertised bytes, color)
IMAGES = {
    "/img/IMG_1234.jpg": ("image/png", 450_000, (200, 30, 30)),
    "/img/hero.webp": ("image/webp", 80_000, (30, 200, 30)),
    "/img/logo.png": ("image/png", 12_000, (30, 30, 200)),
    "/img/stuffed.png": ("image/png", 5_000, (200, 200, 30)),
    "/img/cc.jpg": ("image/png", 30_000, (30, 200, 200)),
    "/img/logo-copy.png": ("image/png", 12_000, (30, 30, 200)),
    "/p/a.png": ("image/png", 9_000, (120, 120, 120)),
    "/p/stock.png": ("image/png", 40_000, (90, 10, 140)),
}
IMG_PAGE = f"""<h1>Running shoes</h1>
<img src="/img/IMG_1234.jpg" alt="IMG_1234.jpg" width="800" height="600">
<img src="/img/hero.webp" alt="Red running shoes on a track" width="800" height="600">
<img src="/img/logo.png">
<img src="/img/stuffed.png" alt="shoes, running shoes, cheap shoes, best shoes shoes" width="100" height="100" loading="lazy">
<figure><img src="/img/cc.jpg" alt="Lake at dawn" width="400" height="300" loading="lazy"><figcaption>Lake at dawn
<a rel="license" href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a></figcaption></figure>
<img src="{CDN}/p/a.png" alt="" width="300" height="200" loading="lazy">
<img src="/img/logo-copy.png" alt="Company logo" width="100" height="100" loading="lazy">
<img src="{STOCK}/p/stock.png" alt="Stock photo of a runner" width="300" height="200" loading="lazy">
<img src="/pixel.gif" width="1" height="1" alt="">
<img src="/img/missing.png" alt="Missing picture" width="100" height="100" loading="lazy">"""


def imgsite(path: str, method: str, host: str) -> httpx.Response | None:
    if host == "imgsite.example.com" and path == "/sitemap.xml":
        body = f"<url><loc>{IMG}/</loc></url><url><loc>{IMG}/about</loc></url>"
        return httpx.Response(200, text=f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>',
                              headers={"content-type": "application/xml"})
    if host == "imgsite.example.com" and path == "/":
        return _html(IMG_PAGE, '<title>Running shoes | ImgSite</title><meta property="og:image" content="/img/hero.webp">')
    if host == "imgsite.example.com" and path == "/about":
        return _html('<h1>About</h1><img src="/img/logo.png" alt="ImgSite logo" width="100" height="100" loading="lazy">',
                     "<title>About | ImgSite</title>")
    if path == "/img/missing.png":
        return httpx.Response(404, text="missing", headers={"content-type": "text/plain"})
    if path in IMAGES:
        ctype, size, color = IMAGES[path]
        if method == "HEAD":
            return httpx.Response(200, headers={"content-type": ctype, "content-length": str(size)})
        return httpx.Response(200, content=_png(color), headers={"content-type": ctype})
    return None


# A private SearXNG (tests set SEARXNG_URL=http://searx.internal): JSON results pointing at the shop, a social site, a
# file, and the shop again (the Web Researcher keeps the shop pages, drops the rest).
SEARX = "http://searx.internal"


def searx(query: str) -> httpx.Response:
    results = [{"url": f"{SHOP}/product/1", "title": "Product 1", "content": "Price and details"},
               {"url": f"{SHOP}/product/2", "title": "Product 2", "content": "Price and details"},
               {"url": "https://www.facebook.com/scrapershop", "title": "Scraper Shop on Facebook", "content": ""},
               {"url": f"{SHOP}/catalogue.pdf", "title": "Catalogue", "content": ""},
               {"url": f"{SHOP}/product/1", "title": "Product 1 again", "content": ""}]
    return httpx.Response(200, json={"query": query, "results": results})


def route(request: httpx.Request) -> httpx.Response | None:
    host, path = request.url.host, request.url.path
    if host == "searx.internal" and path == "/search":
        return searx(str(request.url.params.get("q") or ""))
    if host == "shop.scraper.example.com":
        return shop(path, request.url.query.decode() if isinstance(request.url.query, bytes) else str(request.url.query))
    if host == "blog.rival.example.com":
        return rival(path)
    if host in ("imgsite.example.com", "cdn.imgsite.example.com", "photos.thirdparty.example.net"):
        return imgsite(path, request.method, host) or httpx.Response(404, text="Not found", headers={"content-type": "text/html"})
    return None
