"""lead_finder (Lead Room): search phrases and/or seed websites -> one lead per company, with the business contact
details the company publishes on its own website.

1. Discover: each search phrase ("dental clinics in Pune") goes to the workspace's search API connection; seed websites
   are added as given. Results are reduced to one homepage per company; directories, marketplaces, social networks and
   your excluded domains are dropped.
2. Enrich: the homepage plus its contact/about page are read through the polite fetcher (robots.txt, rate limits).
   Public emails (mailto links and visible text), phone numbers (tel: links), social profiles, the company name and
   description are collected. No model is used: everything comes from the page.

Output items: title = company, url = website, summary = description, text = page excerpt (for the qualifier), data =
{company, website, domain, email, emails, phone, linkedin, facebook, instagram, x, source_query}.
Only publicly published business contacts are collected; the Lead Room's outreach rules (review, unsubscribe,
suppression, daily cap) apply to every email sent to them."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from lxml import etree
from lxml import html as lxml_html

from app.platform.agents.common import fetch
from app.platform.flow import FlowItem
from app.platform.tools import invoke
from app.services.text import normalize_space

# Sites that list businesses rather than being one: never a lead themselves.
DIRECTORY_DOMAINS = (
    "justdial.com", "sulekha.com", "indiamart.com", "tradeindia.com", "yelp.com", "yellowpages.com", "facebook.com", "instagram.com",
    "linkedin.com", "twitter.com", "x.com", "youtube.com", "wikipedia.org", "google.com", "maps.google.com", "amazon.in", "amazon.com",
    "flipkart.com", "quora.com", "reddit.com", "medium.com", "glassdoor.com", "naukri.com", "indeed.com", "clutch.co", "goodfirms.co",
    "practo.com", "zomato.com", "swiggy.com", "tripadvisor.com", "booking.com", "magicbricks.com", "99acres.com", "crunchbase.com",
    "pinterest.com", "apple.com", "play.google.com", "trustpilot.com", "g2.com", "capterra.com",
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}")
JUNK_EMAIL = re.compile(r"(\.(png|jpe?g|gif|svg|webp|avif|css|js)$)|(^(no-?reply|donotreply|example|test|user|name|your|email)@)|"
                        r"(@(example|domain|email|sentry|wixpress|sentry-next|godaddy)\.)", re.I)
PREFERRED_LOCAL = ("hello", "info", "contact", "sales", "enquiry", "enquiries", "business", "office", "team", "support")
CONTACT_HINTS = ("contact", "about", "reach-us", "get-in-touch", "connect")
SOCIAL = {"linkedin": "linkedin.com", "facebook": "facebook.com", "instagram": "instagram.com", "x": ("twitter.com", "x.com")}


def bare_host(url: str) -> str:
    host = (urlsplit(url if "://" in url else f"https://{url}").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def homepage(url: str) -> str | None:
    parts = urlsplit(url if "://" in url else f"https://{url}")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return f"{parts.scheme}://{parts.hostname}/"


def is_excluded(host: str, extra: list[str]) -> bool:
    blocked = [*DIRECTORY_DOMAINS, *(bare_host(e) for e in extra if e.strip())]
    return any(host == d or host.endswith("." + d) for d in blocked)


def pick_email(emails: list[str], domain: str) -> str | None:
    """Prefer a role address on the company's own domain, then any own-domain address, then anything else."""
    own = [e for e in emails if e.split("@", 1)[1].endswith(domain)]
    for pool in (own, emails):
        for local in PREFERRED_LOCAL:
            for e in pool:
                if e.split("@", 1)[0] == local:
                    return e
        if pool:
            return pool[0]
    return None


def parse_contacts(html: str, base_url: str) -> dict[str, Any]:
    """Emails, phones, socials, name, description and contact-page links from one page."""
    out: dict[str, Any] = {"emails": [], "phones": [], "socials": {}, "contact_links": [], "name": None, "description": None, "text": ""}
    try:
        tree = lxml_html.fromstring(html or "<html></html>")
    except (ValueError, etree.ParserError):
        return out
    emails: list[str] = []
    for href in tree.xpath("//a/@href"):
        h = str(href).strip()
        low = h.lower()
        if low.startswith("mailto:"):
            emails.append(h[7:].split("?")[0])
        elif low.startswith("tel:"):
            num = re.sub(r"[^\d+]", "", h[4:])
            if 8 <= len(num.lstrip("+")) <= 15 and num not in out["phones"]:
                out["phones"].append(num)
        else:
            absolute = urljoin(base_url, h)
            host = bare_host(absolute)
            for key, domains in SOCIAL.items():
                doms = domains if isinstance(domains, tuple) else (domains,)
                if any(host == d or host.endswith("." + d) for d in doms) and key not in out["socials"] and urlsplit(absolute).path.strip("/"):
                    out["socials"][key] = absolute.split("?")[0]
            if host == bare_host(base_url) and any(k in low for k in CONTACT_HINTS) and absolute not in out["contact_links"]:
                out["contact_links"].append(absolute)
    for bad in tree.xpath("//script|//style|//noscript"):
        bad.drop_tree()
    text = normalize_space(tree.text_content())
    emails += EMAIL_RE.findall(text.replace(" [at] ", "@").replace("(at)", "@"))
    out["emails"] = list(dict.fromkeys(e.strip(".").lower() for e in emails if not JUNK_EMAIL.search(e.strip("."))))
    site_name = tree.xpath("string(//meta[@property='og:site_name']/@content)").strip()
    title = normalize_space(tree.xpath("string(//title)"))
    out["name"] = site_name or (re.split(r"\s[|\-–—:]\s", title)[0].strip() if title else None)
    out["description"] = (tree.xpath("string(//meta[translate(@name,'DESCRIPTION','description')='description']/@content)").strip()
                          or tree.xpath("string(//meta[@property='og:description']/@content)").strip() or None)
    out["text"] = text[:3000]
    return out


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    max_leads = int(cfg.get("max_leads", 25))
    exclude = list(cfg.get("exclude_domains") or [])
    candidates: list[tuple[str, str]] = []  # (homepage, source)
    for site in cfg.get("websites") or []:
        if homepage(site):
            candidates.append((homepage(site), "seed"))
    for it in items:  # websites handed over by an earlier step (e.g. a URL collector)
        if it.url and homepage(it.url):
            candidates.append((homepage(it.url), it.data.get("source_query") or "previous step"))

    queries = [q for q in cfg.get("queries") or [] if q.strip()]
    conn_ids = cfg.get("search_connection") or []
    if queries and not conn_ids:
        raise ValueError("Pick a 'Web search API' connection to search with (or list seed websites instead)")
    for q in queries:
        await ctx.check_cancel()
        try:
            results = await invoke(ctx, "web.search_api", summary=lambda r: {"results": len(r)}, connection_id=conn_ids[0], query=q,
                                   limit=int(cfg.get("results_per_query", 10)))
        except ValueError as exc:
            await ctx.log(f"Search failed for '{q}': {exc}", "warn")
            continue
        candidates += [(homepage(r["url"]), q) for r in results if homepage(r["url"])]

    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for url, source in candidates:
        host = bare_host(url)
        if host in seen or is_excluded(host, exclude):
            continue
        seen.add(host)
        unique.append((url, source))
    await ctx.log(f"{len(unique)} company website(s) to check from {len(candidates)} result(s)")

    out: list[FlowItem] = []
    require_email = bool(cfg.get("require_email", True))
    for url, source in unique:
        if len(out) >= max_leads:
            break
        await ctx.check_cancel()
        await ctx.agent_ctx.beat()
        res = await fetch(ctx, url)
        if res is None:
            continue
        base = res.final_url or url
        info = parse_contacts(res.text, base)
        for link in info["contact_links"][:2]:  # the contact / about page usually holds the address
            if info["emails"] and info["phones"]:
                break
            page = await fetch(ctx, link)
            if page is None:
                continue
            more = parse_contacts(page.text, page.final_url or link)
            info["emails"] = list(dict.fromkeys(info["emails"] + more["emails"]))
            info["phones"] = list(dict.fromkeys(info["phones"] + more["phones"]))
            info["socials"] = {**more["socials"], **info["socials"]}
        domain = bare_host(base)
        email = pick_email(info["emails"], domain)
        if require_email and not email:
            await ctx.log(f"No public email on {domain}: skipped")
            continue
        company = info["name"] or domain
        data = {"company": company, "website": homepage(base), "domain": domain, "email": email, "emails": info["emails"][:5],
                "phone": info["phones"][0] if info["phones"] else None, "source_query": source,
                **{k: info["socials"].get(k) for k in SOCIAL}}
        out.append(FlowItem(title=company, url=homepage(base), summary=info["description"], text=info["text"], source_name=domain, data=data))
    await ctx.log(f"Found {len(out)} lead(s)" + (" with a public email" if require_email else ""))
    return out
