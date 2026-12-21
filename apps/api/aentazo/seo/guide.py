"""One standard shape for every audit finding, and platform playbooks (deterministic, no model).

A finding is {check, severity, evidence} from the checks. `enrich()` adds what a person needs to act on it, always in
the same fields:

    evidence        what was observed on the page (never a guess)
    assumption      what the check could not see (so nobody mistakes a static read for a measurement)
    fix             what to change
    where           where to change it on THIS site's platform (Webflow, WordPress, Next.js, Shopify, generic)
    priority        P1 (do first) / P2 / P3, from severity
    how_to_verify   how to re-check after the change (the Publisher & Verifier / a re-crawl does this)
    outcome         always: the fix removes the problem; it does not promise rankings, traffic or conversions

Platform detection reads the page HTML only (generator tag, asset hosts, framework markers)."""

from __future__ import annotations

import re
from typing import Any

OUTCOME = "Fixing this removes the problem found. It says nothing about future rankings, traffic or conversions."
PRIORITY = {"critical": "P1", "major": "P2", "minor": "P3"}

PLATFORM_MARKERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("webflow", ("data-wf-site", "data-wf-page", "website-files.com", 'content="webflow"', "assets-global.website-files")),
    ("shopify", ("cdn.shopify.com", "shopify.theme", "myshopify.com")),
    ("wordpress", ("/wp-content/", "/wp-includes/", 'content="wordpress')),
    ("nextjs", ("/_next/static/", "__next_data__", 'id="__next"')),
    ("wix", ("wixstatic.com", "x-wix-", "wix.com website builder")),
    ("squarespace", ("static1.squarespace.com", "squarespace.com", "sqs-block")),
    ("ghost", ('content="ghost', "ghost/portal")),
)
PLATFORM_NAMES = {"webflow": "Webflow", "shopify": "Shopify", "wordpress": "WordPress", "nextjs": "Next.js", "wix": "Wix",
                  "squarespace": "Squarespace", "ghost": "Ghost", "generic": "your site"}


def detect_platform(html: str | None) -> str:
    """The site builder, from markers in the page HTML. 'generic' when nothing matches (never guessed)."""
    low = (html or "")[:400_000].lower()
    for name, markers in PLATFORM_MARKERS:
        if any(m in low for m in markers):
            return name
    return "generic"


GENERIC_FIX_WHERE = "Where this page is edited (its template or the CMS editor); see the fix above."

# check -> (assumption, how_to_verify)
GUIDE: dict[str, tuple[str, str]] = {
    "missing_title": ("The title may be set by JavaScript after load; this reads the HTML as delivered.", "Re-fetch the page: <title> is present and 30–60 characters."),
    "title_length": ("Search engines may rewrite titles; length is a guideline, not a rule.", "Re-fetch: the <title> is within range."),
    "missing_meta": ("Google may write its own snippet; a good description still helps clicks.", "Re-fetch: meta description is present and 70–160 characters."),
    "meta_length": ("Snippets are truncated by pixel width, not characters.", "Re-fetch: the description is within range."),
    "missing_h1": ("The heading may be injected by JavaScript.", "Re-fetch: exactly one <h1> with the page topic."),
    "multiple_h1": ("Several H1s are allowed by HTML5; one is clearer for readers and tools.", "Re-fetch: one <h1>."),
    "missing_canonical": ("Without a canonical Google picks one itself, usually correctly.", "Re-fetch: <link rel=canonical> points to this page."),
    "missing_og": ("Only affects link previews on social and chat apps.", "Share the URL in a link debugger: title, description and image appear."),
    "missing_jsonld": ("Structured data is optional and gives no ranking guarantee.", "Run the page through Google's Rich Results Test."),
    "thin_content": ("Word count is a proxy; a short page can still be the right answer.", "Re-crawl: the page has the intended depth."),
    "broken": ("The page may be down only for this crawler or this moment.", "Re-fetch: HTTP 200, or a 301 to the right page."),
    "unreachable": ("Could be a temporary outage, a firewall or robots.txt blocking the crawler.", "Re-fetch from another network: HTTP 200."),
    "not_indexable": ("Intentional noindex or a deliberate canonical to another page are valid; this only reports them.", "Re-fetch: no noindex, canonical points to itself; then Search Console URL Inspection."),
    "hreflang_invalid": ("Only checks syntax and self-reference, not that every alternate URL exists.", "Re-fetch: valid codes, absolute URLs, the page lists itself."),
    "missing_alt": ("Decorative images may correctly have empty alt text.", "Re-fetch: every content image has descriptive alt text."),
    "duplicate_content": ("Near-copy detection compares visible text fingerprints, not intent.", "Re-crawl: pages differ or one canonicalises to the other."),
    "broken_links": ("Status comes from the pages crawled in this run.", "Re-crawl: no internal link points to a 4xx/5xx page."),
    "redirected": ("The redirect may be intentional (http→https, trailing slash).", "Re-fetch: the listed URL answers 200 directly, or links point to the final URL."),
    "redirect_chain": ("Only hops seen by the fetcher are counted.", "Re-fetch: one hop (or none) to the final URL."),
    "blocked_by_robots": ("robots.txt may block it on purpose.", "Open /robots.txt: the path is allowed; re-crawl."),
    "not_in_sitemap": ("Sitemaps are a hint; a page can be indexed without being listed.", "Re-read /sitemap.xml: the URL is listed once."),
    "orphan": ("Only links on pages this run crawled are counted (see the orphan confidence).", "Re-crawl: at least one internal link points to the page."),
    "form_no_labels": ("Labels set by JavaScript are not seen.", "Re-fetch, then tab through the form with a screen reader or keyboard."),
    "form_get_method": ("The action may be a search form; only contact-style fields are flagged.", "Submit the form: the URL does not contain the entered values."),
    "form_no_spam_guard": ("Spam filtering may happen server-side; a static read cannot see it.", "Submit the spam test from the form test matrix: it is rejected."),
    "form_input_types": ("Browsers help on mobile only when the input type matches.", "Re-fetch: email/tel/number fields use the right type."),
    "form_many_fields": ("Long forms can be right for qualified leads.", "Compare completion rate before and after."),
    "form_no_action": ("Forms handled by JavaScript have no visible action; routing cannot be classified.", "Submit a test entry and confirm it arrives (email/CRM/webhook)."),
    "no_analytics": ("Analytics may be injected by a consent tool after the visitor accepts.", "Reload with consent granted: a GA4/GTM request appears in the network tab."),
    "legacy_analytics": ("Universal Analytics (UA-) stopped processing data in 2023.", "Re-fetch: a G- (GA4) tag is present."),
    "duplicate_tracking": ("A duplicate tag can still send once if the second is blocked.", "GA4 DebugView: one event per action."),
    "tracking_overlap": ("GTM may or may not also fire a GA4 config; open the container to confirm.", "GA4 DebugView / Tag Assistant: one page_view per page."),
    "no_lead_event": ("The lead event may be set up inside GTM, which is not visible in the page HTML.", "Submit a real test lead: one generate_lead appears in DebugView."),
    "render_blocking_scripts": ("Lab hint from static HTML. Field data (CrUX) is not used here.", "Re-run PageSpeed Insights: the render-blocking audit no longer lists the script."),
    "no_image_dimensions": ("Layout shift also depends on CSS aspect-ratio rules this check cannot see.", "PageSpeed / Lighthouse: CLS and the 'image elements have explicit width and height' audit."),
    "lcp_image_lazy": ("The largest element is estimated as the first large image; the real LCP element may differ.", "PageSpeed Insights: LCP element and 'Largest Contentful Paint image was lazily loaded'."),
    "font_display": ("Fonts may be self-hosted with display rules in CSS files not read here.", "PageSpeed: 'Ensure text remains visible during webfont load'."),
    "embed_not_lazy": ("Only iframes in the HTML are seen.", "PageSpeed: 'Defer offscreen images / reduce third-party usage'."),
    "heavy_third_party": ("Counts script hosts in the HTML, not their real weight.", "PageSpeed: third-party summary and total blocking time."),
    "no_viewport": ("Responsive CSS without the tag still renders as a desktop page on phones.", "Mobile-friendly check / device emulation: no horizontal scroll."),
    "no_primary_cta": ("'Above the fold' is estimated from document order, not a rendered screenshot.", "Open the page at 390×844 and 1440×900: a primary action is visible without scrolling."),
    "vague_cta": ("Button text may be changed by JavaScript.", "Re-fetch: the CTA says what happens next."),
    "no_social_proof": ("Proof can be loaded by a widget (reviews, logos) that is not in the HTML.", "Re-fetch / screenshot: proof appears near the CTA."),
    "weak_promise": ("A clear promise is partly judgement; this checks structure (one H1 plus a supporting line).", "Ask five people to say what the page offers after 5 seconds."),
}

# (check, platform) -> where to change it. Anything missing falls back to the generic location.
WHERE: dict[tuple[str, str], str] = {
    ("missing_title", "webflow"): "Pages panel → the page's gear icon → SEO Settings → Title Tag.",
    ("title_length", "webflow"): "Pages panel → the page's gear icon → SEO Settings → Title Tag.",
    ("missing_meta", "webflow"): "Pages panel → the page's gear icon → SEO Settings → Meta Description.",
    ("meta_length", "webflow"): "Pages panel → the page's gear icon → SEO Settings → Meta Description.",
    ("not_indexable", "webflow"): "Pages panel → page settings → SEO Settings → turn off 'Exclude this page from search results'. A canonical set in Custom Code → Inside <head> tag overrides the default.",
    ("missing_canonical", "webflow"): "Site settings → SEO (global), or the page's Custom Code → Inside <head> tag: <link rel=\"canonical\" href=\"…\">.",
    ("missing_jsonld", "webflow"): "Page settings → Custom Code → Inside <head> tag: paste the JSON-LD <script type=\"application/ld+json\">.",
    ("missing_og", "webflow"): "Page settings → Open Graph Settings (title, description, image).",
    ("missing_alt", "webflow"): "Select the image in the Designer → Settings (gear) → Alt text; CMS images: edit the image field's alt in the Collection item.",
    ("redirected", "webflow"): "Site settings → Hosting → 301 Redirects. Update internal links to the final URL.",
    ("redirect_chain", "webflow"): "Site settings → Hosting → 301 Redirects: point the old URL straight to the final URL.",
    ("form_no_labels", "webflow"): "Select the field in the Designer → add a Label element or set the Settings → Name and use a visible label.",
    ("form_no_spam_guard", "webflow"): "Form settings: enable reCAPTCHA in Site settings → Forms, or add a honeypot field.",
    ("no_analytics", "webflow"): "Site settings → Integrations → Google Analytics, or Custom Code → Head code (GTM snippet).",
    ("render_blocking_scripts", "webflow"): "Site settings → Custom Code: add async/defer to your own scripts; Webflow's own bundle is fixed.",
    ("no_image_dimensions", "webflow"): "Designer: set width/height on images (Webflow writes them) or use aspect-ratio on the image's wrapper.",
    ("missing_title", "wordpress"): "Edit the page → your SEO plugin (Yoast / Rank Math / AIOSEO) → SEO title.",
    ("title_length", "wordpress"): "Edit the page → your SEO plugin → SEO title.",
    ("missing_meta", "wordpress"): "Edit the page → your SEO plugin → Meta description.",
    ("meta_length", "wordpress"): "Edit the page → your SEO plugin → Meta description.",
    ("not_indexable", "wordpress"): "Edit the page → SEO plugin → Advanced → 'Allow search engines to show this page' = Yes; also Settings → Reading: 'Discourage search engines' must be off.",
    ("missing_canonical", "wordpress"): "SEO plugin → Advanced → Canonical URL (plugins add a self-canonical by default).",
    ("missing_jsonld", "wordpress"): "SEO plugin → Schema settings, or a schema plugin; check the theme is not adding a second copy.",
    ("missing_alt", "wordpress"): "Media Library → the image → Alt Text; for post images, select the image block → Alt text in the sidebar.",
    ("redirected", "wordpress"): "Redirection or your SEO plugin's Redirects → add 301 old → final. Update menu and content links.",
    ("redirect_chain", "wordpress"): "Redirection plugin: edit the first rule to point at the final URL.",
    ("no_analytics", "wordpress"): "Site Kit by Google, or a header-snippet plugin; avoid also adding the tag in the theme.",
    ("duplicate_tracking", "wordpress"): "Remove the tag from either the theme header or the plugin, keep one.",
    ("form_no_spam_guard", "wordpress"): "Your form plugin (CF7 / Gravity / WPForms) → enable reCAPTCHA / hCaptcha / Turnstile or its honeypot.",
    ("missing_title", "nextjs"): "app/…/page.tsx → export const metadata = { title } or generateMetadata().",
    ("title_length", "nextjs"): "app/…/page.tsx → metadata.title.",
    ("missing_meta", "nextjs"): "app/…/page.tsx → metadata.description.",
    ("meta_length", "nextjs"): "app/…/page.tsx → metadata.description.",
    ("not_indexable", "nextjs"): "metadata.robots (index: true) and metadata.alternates.canonical in the page or layout.",
    ("missing_canonical", "nextjs"): "metadata.alternates.canonical = '/path' (with metadataBase set in the root layout).",
    ("missing_jsonld", "nextjs"): "Render <script type=\"application/ld+json\" dangerouslySetInnerHTML=…> in the page component.",
    ("missing_og", "nextjs"): "metadata.openGraph, or an opengraph-image.tsx file next to the page.",
    ("missing_alt", "nextjs"): "<Image alt=\"…\" /> (next/image requires alt); check CMS image fields.",
    ("redirected", "nextjs"): "next.config.js → redirects() with permanent: true; update internal <Link href> to the final URL.",
    ("redirect_chain", "nextjs"): "next.config.js → redirects(): send the old path straight to the final path.",
    ("no_image_dimensions", "nextjs"): "Use next/image with width and height (or fill + a sized parent).",
    ("lcp_image_lazy", "nextjs"): "<Image priority /> on the hero image (priority disables lazy loading and preloads it).",
    ("render_blocking_scripts", "nextjs"): "Use next/script with strategy=\"afterInteractive\" or \"lazyOnload\".",
    ("font_display", "nextjs"): "Use next/font (display: 'swap') instead of a <link> to Google Fonts.",
    ("no_analytics", "nextjs"): "@next/third-parties/google → <GoogleAnalytics gaId=… /> or <GoogleTagManager /> in the root layout (once).",
    ("missing_title", "shopify"): "Online Store → Pages / Products / Collections → the item → Search engine listing preview → Edit.",
    ("missing_meta", "shopify"): "The item → Search engine listing preview → Edit → Meta description.",
    ("redirected", "shopify"): "Online Store → Navigation → View URL Redirects → Create URL redirect.",
    ("redirect_chain", "shopify"): "Online Store → Navigation → URL Redirects: edit the first redirect to the final URL.",
    ("missing_alt", "shopify"): "Product / page media → the image → Add alt text.",
    ("missing_canonical", "shopify"): "theme.liquid <head>: <link rel=\"canonical\" href=\"{{ canonical_url }}\"> (themes include it; check it was not removed).",
    ("no_analytics", "shopify"): "Online Store → Preferences → Google Analytics / Customer events (pixels), not pasted into theme.liquid.",
}

GENERIC_WHERE = {
    "broken": "Restore the page, or add a 301 redirect to the closest live page (server/CDN rules or your CMS redirect manager).",
    "unreachable": "Server, DNS or firewall settings; also check robots.txt and any bot protection that blocks crawlers.",
    "broken_links": "The page that contains the link: edit or remove the link; or restore/redirect the target.",
    "duplicate_content": "Choose the main page; on the copy add <link rel=\"canonical\" href=\"main page\"> or 301 redirect it, or rewrite it to be distinct.",
    "thin_content": "The page content: add the information a visitor came for, or merge the page into a stronger one.",
    "missing_og": "<head>: og:title, og:description and og:image meta tags.",
    "missing_jsonld": "<head> or body: <script type=\"application/ld+json\"> with the right schema type.",
    "missing_alt": "Each <img alt=\"…\"> (or the image's alt field in the CMS).",
    "hreflang_invalid": "<head>: <link rel=\"alternate\" hreflang=\"en-IN\" href=\"https://…\"> for every language version, including the page itself.",
    "missing_title": "The page template's <head>: <title>…</title>.",
    "title_length": "The page template's <head>: <title>.",
    "missing_meta": "The page template's <head>: <meta name=\"description\" content=\"…\">.",
    "meta_length": "The page template's <head>: <meta name=\"description\">.",
    "missing_h1": "The page content: one <h1> with the main topic.",
    "multiple_h1": "The page content: keep one <h1>, turn the others into <h2>.",
    "missing_canonical": "The page template's <head>: <link rel=\"canonical\" href=\"https://…\">.",
    "not_indexable": "<head>: remove <meta name=\"robots\" content=\"noindex\"> and make the canonical point to the page itself (also check the X-Robots-Tag response header and robots.txt).",
    "redirected": "Server or CDN redirect rules (301); then update internal links to the final URL.",
    "redirect_chain": "Server or CDN redirect rules: send each old URL directly to the final URL.",
    "blocked_by_robots": "/robots.txt: remove the Disallow rule that matches this path.",
    "not_in_sitemap": "The sitemap generator: include the URL, or noindex/redirect it if it should not exist.",
    "orphan": "Add a descriptive link from a related page (see the internal link action plan).",
    "form_no_labels": "Each form field: <label for=id> or aria-label.",
    "form_get_method": "<form method=\"post\">.",
    "form_no_spam_guard": "The form: add a honeypot field and/or a captcha (reCAPTCHA / hCaptcha / Turnstile).",
    "form_input_types": "<input type=\"email\"> / type=\"tel\" with autocomplete attributes.",
    "no_analytics": "One GA4 (gtag) or GTM snippet in <head> on every page.",
    "legacy_analytics": "Replace UA- tags with a GA4 G- tag or GTM.",
    "duplicate_tracking": "Keep a single snippet per property; remove the duplicate from the template or plugin.",
    "no_lead_event": "Fire generate_lead only on a successful submission (thank-you page or the success callback).",
    "render_blocking_scripts": "<script src defer> or async for scripts not needed before first paint.",
    "no_image_dimensions": "<img width height> (or CSS aspect-ratio) so the browser reserves space.",
    "lcp_image_lazy": "Remove loading=\"lazy\" from the main above-the-fold image; add fetchpriority=\"high\".",
    "font_display": "Google Fonts URL: add &display=swap; self-hosted: font-display: swap in @font-face.",
    "embed_not_lazy": "<iframe loading=\"lazy\"> for videos and maps below the fold.",
    "heavy_third_party": "Remove unused tags; load the rest after interaction (tag manager triggers).",
    "no_viewport": "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.",
    "no_primary_cta": "Put one clear primary button in the first screen.",
    "vague_cta": "Rename the button to the outcome (e.g. 'Get a free quote').",
    "no_social_proof": "Add a testimonial, rating or customer logos next to the main CTA.",
    "weak_promise": "One H1 that states the offer, plus a supporting line under it.",
}


def where(check: str, platform: str) -> str:
    return WHERE.get((check, platform)) or GENERIC_WHERE.get(check) or GENERIC_FIX_WHERE


def enrich(finding: dict[str, Any], *, platform: str = "generic", fix: str | None = None) -> dict[str, Any]:
    """Adds the standard fields to a finding in place (never overwrites ones the check set itself)."""
    check = finding.get("check", "")
    assumption, verify = GUIDE.get(check, ("Read from the HTML as delivered; JavaScript-added content is not seen.", "Re-crawl the page after the change."))
    finding.setdefault("priority", PRIORITY.get(finding.get("severity", "minor"), "P3"))
    finding.setdefault("assumption", assumption)
    finding.setdefault("how_to_verify", verify)
    finding.setdefault("where", where(check, platform))
    if fix:
        finding.setdefault("fix", fix)
    finding.setdefault("outcome", OUTCOME)
    finding.setdefault("platform", platform)
    return finding


def render_finding(f: dict[str, Any]) -> list[str]:
    """Markdown bullet lines for one finding in the standard shape."""
    out = [f"- **Evidence:** {f.get('evidence', '')}"]
    for key, label in (("assumption", "Assumption"), ("fix", "Fix"), ("where", "Where to apply"), ("priority", "Priority"),
                       ("how_to_verify", "How to verify")):
        if f.get(key):
            out.append(f"  - **{label}:** {f[key]}")
    return out


def slugify_platform(p: str) -> str:
    return re.sub(r"[^a-z]", "", (p or "generic").lower()) or "generic"
