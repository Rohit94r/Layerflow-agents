"""Business profile: what kind of website this is and which SEO features fit it (deterministic rules).

Every room used to assume an education site with cities and courses. Most websites are not: a SaaS product, a shop, an
agency or a blog has no city pages to build. The profile decides from the site's own text which features apply, so a
room switches city/course features off for a product site instead of failing, and every writer knows what the
business sells and to whom.

    profile = build(pages, cities=..., courses=...)   # pages: [(url, visible text, html)]
    profile["features"]["city_pages"]                  # False for a product site → city planning is skipped
    prompt_block(profile)                              # BUSINESS PROFILE block added to every agent prompt

The model only writes the one-line summary / audience / offerings (see the agents); the type, the features and the
topics are rules and always carry the words they came from."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from aentazo.platform.extract import parse_html

SITE_TYPES = ("education", "local_business", "saas", "ecommerce", "agency", "publisher", "general")
LABELS = {
    "education": "Education (colleges, courses, admissions)",
    "local_business": "Local business (serves customers in specific cities)",
    "saas": "Software / app product",
    "ecommerce": "Online shop",
    "agency": "Services / agency",
    "publisher": "Blog / publisher",
    "general": "Business website",
}
# type → evidence patterns on the visible text (lower-cased)
SIGNALS: dict[str, tuple[str, ...]] = {
    "saas": (r"\bfree trial\b", r"\bsign ?in\b", r"\blog ?in\b", r"\bsign ?up\b", r"\bget started\b", r"\bpricing\b", r"\bper month\b",
             r"/\s?mo(nth)?\b", r"\bintegrations?\b", r"\bdashboard\b", r"\bapi\b", r"\bworkflows?\b", r"\bautomat(e|ion)\b",
             r"\bplatform\b", r"\bfeatures\b", r"\bsaas\b", r"\bbook a demo\b", r"\brequest a demo\b"),
    "ecommerce": (r"\badd to cart\b", r"\bcart\b", r"\bcheckout\b", r"\bbuy now\b", r"\bfree shipping\b", r"\bin stock\b",
                  r"\bshop now\b", r"\breturns?\b policy", r"\bproducts?\b", r"\bsale\b"),
    "education": (r"\badmissions?\b", r"\bcolleges?\b", r"\buniversit(y|ies)\b", r"\bcourses?\b", r"\bplacements?\b",
                  r"\bentrance exams?\b", r"\bstudents?\b", r"\bfees\b"),
    "local_business": (r"\bnear me\b", r"\bvisit us\b", r"\bour (store|clinic|office|branch)(es)?\b", r"\bopening hours\b",
                       r"\bbook an? (appointment|visit)\b", r"\bdirections\b", r"\bserving\b", r"\bbranches\b", r"\bcall us\b"),
    "agency": (r"\bour services\b", r"\bour clients\b", r"\bcase stud(y|ies)\b", r"\bportfolio\b", r"\bhire us\b",
               r"\bget a quote\b", r"\bconsult(ing|ation)\b", r"\bagency\b"),
    "publisher": (r"\bread more\b", r"\blatest (posts|articles|news)\b", r"\bsubscribe\b", r"\bnewsletter\b", r"\bminute read\b",
                  r"\bmin read\b", r"\bauthor\b"),
}
GENERIC_HEADINGS = {
    "home", "menu", "features", "pricing", "blog", "help", "contact", "contact us", "about", "about us", "sign in", "log in", "login",
    "get started", "faq", "faqs", "resources", "company", "product", "products", "legal", "privacy policy", "terms", "careers",
    "platforms", "solutions", "learn more", "read more", "subscribe", "newsletter", "follow us", "testimonials", "our team",
}
STOP = {"the", "a", "an", "and", "or", "for", "to", "of", "in", "on", "with", "your", "you", "our", "we", "is", "are", "it", "that",
        "this", "be", "by", "at", "as", "from", "all", "one", "no", "not", "nothing", "way", "every", "what", "how", "why", "into",
        "once", "each", "get", "make", "many", "more", "very", "just", "also", "can", "will", "need", "like", "use", "new", "any",
        "own", "its", "their", "them", "they", "who", "has", "have", "was", "were", "yes", "per", "up", "out", "so", "than", "then",
        "read", "article", "articles", "min", "mins", "minute", "minutes", "ago", "posted", "updated", "views", "comments", "share",
        "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "january", "february", "march",
        "april", "june", "july", "august", "september", "october", "november", "december", "actually", "without", "instead",
        "may", "might", "should", "would", "could", "does", "did", "done", "here", "there", "when", "where", "which", "while",
        # sign-up, billing and legal words: on every product site, never a blog subject
        "free", "sign", "signup", "started", "required", "credit", "card", "deletion", "delete", "privacy", "terms", "cookie",
        "cookies", "policy", "gdpr", "zero", "login", "logout", "password", "passwords", "disconnect", "refund", "cancel", "trial"}
# commercial / navigation phrases that are not subjects to write about
BORING = {"free trial", "simple pricing", "per month", "sign in", "get started", "frequently asked", "asked questions",
          "learn more", "read more", "contact us", "privacy policy", "all rights", "rights reserved", "book demo", "start free"}


def _count(patterns: tuple[str, ...], text: str) -> tuple[int, list[str]]:
    hits, found = 0, []
    for p in patterns:
        m = re.findall(p, text)
        if m:
            hits += min(len(m), 5)
            found.append(re.search(p, text).group(0))  # type: ignore[union-attr]
    return hits, found


def headings(html: str) -> list[str]:
    """h1-h3 texts of a page, cleaned (no navigation words, 2-10 words)."""
    if not html:
        return []
    try:
        tree = parse_html(html)
    except Exception:  # noqa: BLE001 - a broken page has no headings
        return []
    out = []
    for node in tree.xpath("//h1|//h2|//h3"):
        t = " ".join(" ".join(node.itertext()).split())
        if 2 <= len(t.split()) <= 10 and t.lower().strip(" .:!") not in GENERIC_HEADINGS:
            out.append(t[:90])
    return out


def topic_phrases(texts: list[str], limit: int = 12, *, strong: list[str] | None = None) -> list[str]:
    """Repeated 2-3 word phrases of the site (its subjects), most frequent first. Each text counts a phrase once (a
    blog list repeating one title is not a subject); `strong` texts (headings, the meta description) count double. A 3-word phrase as frequent as its 2-word parts replaces them, so
    "social media scheduling" wins over "media scheduling"."""
    counts: Counter[str] = Counter()

    def add(text: str, weight: int) -> None:
        seen: set[str] = set()
        words = re.findall(r"[a-z][a-z0-9+&'-]{1,}", text.lower())
        for n in (2, 3):
            for i in range(len(words) - n + 1):
                gram = words[i: i + n]
                if any(w in STOP or len(w) < 3 for w in gram):
                    continue
                phrase = " ".join(gram)
                if phrase in BORING or any(b in phrase for b in BORING):
                    continue
                seen.add(phrase)
        for phrase in seen:  # once per text: a blog list repeating one title is not a subject of the site
            counts[phrase] += weight

    for t in texts:
        add(t, 1)
    for t in strong or []:
        add(t, 2)
    for phrase, c in list(counts.items()):
        parts = phrase.split()
        if len(parts) == 3 and c >= 2:
            for sub in (" ".join(parts[:2]), " ".join(parts[1:])):
                if counts.get(sub, 0) <= c + 1:
                    counts.pop(sub, None)
    out: list[str] = []
    ranked = sorted(((c * (1 + 0.5 * (len(p.split()) - 2)), p) for p, c in counts.items() if c >= 2), key=lambda t: (-t[0], t[1]))
    for _, phrase in ranked:
        if len(out) >= limit:
            break
        if any(phrase in o or o in phrase for o in out):
            continue
        out.append(phrase)
    return out


def classify(text: str, *, cities: list[str], courses: list[str], city_mentions: int = 0) -> tuple[str, dict[str, Any]]:
    """(site_type, {type: {score, found}}). Courses and repeated city mentions push education / local; product words
    push saas / ecommerce. Ties go to the more specific type."""
    low = text.lower()
    scores: dict[str, dict[str, Any]] = {}
    for kind, pats in SIGNALS.items():
        score, found = _count(pats, low)
        scores[kind] = {"score": score, "found": found[:6]}
    scores["education"]["score"] += 4 * len(courses)
    if cities:
        scores["local_business"]["score"] += min(city_mentions, 10)
    best = max(scores, key=lambda k: (scores[k]["score"], -SITE_TYPES.index(k)))
    if scores[best]["score"] < 3:
        return "general", scores
    if best == "education" and not courses and scores["saas"]["score"] >= scores["education"]["score"] - 2:
        best = "saas"  # "students" on a product page does not make a college
    return best, scores


def features_for(site_type: str, *, cities: list[str], courses: list[str], city_mentions: int) -> dict[str, dict[str, Any]]:
    """Which SEO features fit this site, each with the plain reason shown to the client."""
    local = bool(cities) and (site_type in ("education", "local_business") or city_mentions >= 6)
    city = {"on": local, "why": (f"Your site names {len(cities)} city(ies), so pages per city are planned"
                                 if local else "Your site is not city-based, so city pages are skipped")}
    course = {"on": bool(courses) and local, "why": ("Courses found on your site" if courses
                                                      else "No courses on your site, so course pages are skipped")}
    return {
        "city_pages": city,
        "course_pages": course,
        "local_facts": {"on": local, "why": "Local facts are read for each city" if local else "Not needed: no city pages"},
        "topic_blogs": {"on": True, "why": "Blogs are planned from what your business offers and what people search for"},
        "site_audit": {"on": True, "why": "Every site gets the technical audit"},
        "competitors": {"on": True, "why": "Competitors' new posts become topic ideas when you add their websites"},
        "product_pages": {"on": site_type in ("saas", "ecommerce", "agency"),
                          "why": "Comparison, how-to and use-case blogs fit a product" if site_type in ("saas", "ecommerce", "agency")
                          else "Not a product site"},
    }


def build(pages: list[tuple[str, str, str]], *, site: str, brand: str | None, cities: list[str], courses: list[str],
          city_mentions: int, description: str = "") -> dict[str, Any]:
    """The rule part of the profile. pages = [(url, visible text, html)]."""
    all_text = "\n".join(t for _, t, _ in pages)
    site_type, scores = classify(all_text + " " + description, cities=cities, courses=courses, city_mentions=city_mentions)
    heads: list[str] = []
    for _, _, html in pages:
        for h in headings(html):
            if h not in heads:
                heads.append(h)
    topics = topic_phrases([t[:4000] for _, t, _ in pages], strong=[description] + heads)
    feats = features_for(site_type, cities=cities, courses=courses, city_mentions=city_mentions)
    return {
        "website": site, "brand": brand, "site_type": site_type, "site_type_label": LABELS[site_type],
        "signals": scores[site_type]["found"] if site_type in scores else [],
        "local": feats["city_pages"]["on"], "cities": cities if feats["city_pages"]["on"] else [], "courses": courses,
        "description": description[:300], "headings": heads[:20], "topics": topics,
        "summary": description[:300], "audience": "", "offerings": [], "features": feats, "pages_read": len(pages),
    }


def is_local(profile: dict[str, Any] | None) -> bool | None:
    """True / False when a profile says so, None when there is no profile yet."""
    if not isinstance(profile, dict) or "local" not in profile:
        return None
    return bool(profile.get("local"))


ANSWER_LINES = (
    ("business_name", "Business name"), ("description", "About the business (client's words)"), ("usp", "What makes it different"),
    ("services", "Products / services"), ("product_types", "What they sell"), ("business_type", "Business type"),
    ("ideal_customer", "Ideal customer"), ("industries", "Target industries"), ("job_titles", "Job titles to write for"),
    ("audiences", "Target customers"), ("pain_points", "Customer pain points"), ("goals", "SEO goals"), ("markets", "Markets"),
    ("countries", "Target countries / regions (rank and write for these)"), ("cities", "Service cities / areas"),
    ("competitors", "Competitors (learn from their topics, never copy their text)"),
    ("primary_keywords", "Primary keywords"), ("secondary_keywords", "Secondary keywords"), ("categories", "Blog categories"),
    ("tone", "Tone of voice"), ("content_length", "Article length"), ("ctas", "Calls to action to use"),
    ("languages", "Write in"), ("internal_links", "Pages to link to when relevant"),
    ("avoid", "Never say / never write about"), ("avoid_keywords", "Keywords and names never to use"),
)


def prompt_block(profile: dict[str, Any] | None) -> str:
    """BUSINESS PROFILE block added to agent prompts, so every writer knows what the business is."""
    if not isinstance(profile, dict):
        return ""
    ans = profile.get("answers") if isinstance(profile.get("answers"), dict) else {}
    if not profile.get("site_type") and not ans:
        return ""
    lines = ["BUSINESS PROFILE (read from the client's own website and their onboarding answers; write for this business):"]
    if profile.get("brand") and not ans.get("business_name"):
        lines.append(f"- Brand: {profile['brand']}")
    if profile.get("site_type"):
        lines.append(f"- Type: {profile.get('site_type_label') or profile['site_type']}")
    if profile.get("summary"):
        lines.append(f"- What it does: {profile['summary']}")
    if profile.get("offerings") and not ans.get("services"):
        lines.append(f"- Offers: {', '.join(map(str, profile['offerings'][:8]))}")
    if profile.get("audience") and not ans.get("ideal_customer"):
        lines.append(f"- Audience: {profile['audience']}")
    if profile.get("topics"):
        lines.append(f"- Subjects on the site: {', '.join(map(str, profile['topics'][:10]))}")
    for key, label in ANSWER_LINES:
        v = ans.get(key)
        if isinstance(v, list) and v:
            lines.append(f"- {label}: {', '.join(map(str, v[:12]))}")
        elif isinstance(v, str) and v.strip():
            lines.append(f"- {label}: {v.strip()[:600]}")
    kit = profile.get("brand_kit") if isinstance(profile.get("brand_kit"), dict) else {}
    colors, fonts = (kit.get("colors") or {}), (kit.get("fonts") or {})
    brand_bits = [f"colours {colors.get('primary')}" + (f"/{colors.get('secondary')}" if colors.get("secondary") else "") if colors.get("primary") else "",
                  f"fonts {fonts.get('heading') or ''} {fonts.get('body') or ''}".strip() if fonts.get("heading") or fonts.get("body") else ""]
    if any(brand_bits):
        lines.append(f"- Brand kit: {'; '.join(b for b in brand_bits if b)}. Images and video must use it, never generic off-brand styling.")
    if profile.get("local"):
        lines.append(f"- Local business: yes ({', '.join(map(str, (profile.get('cities') or [])[:8]))})")
    elif profile.get("site_type"):
        lines.append("- Local business: no. Do not write city or 'near me' content; write about the product, its uses, "
                     "how-tos, comparisons and the problems it solves.")
    samples = [s for s in profile.get("style_samples") or [] if isinstance(s, dict)]
    if samples:
        lines.append("STYLE SAMPLES (blogs the client likes: follow their structure, depth and voice; never copy their text):")
        for s in samples[:3]:
            heads = " > ".join(map(str, (s.get("headings") or [])[:8]))
            lines.append(f"- \"{s.get('title')}\" ({s.get('words') or '?'} words){': ' + heads if heads else ''}")
            if s.get("opening"):
                lines.append(f"  Opening: {str(s['opening'])[:400]}")
    return "\n".join(lines)


def feature_lines(profile: dict[str, Any]) -> list[str]:
    feats = profile.get("features") or {}
    return [f"- {'✅' if f.get('on') else '⏭️ skipped'} **{k.replace('_', ' ').capitalize()}**: {f.get('why')}" for k, f in feats.items()]
