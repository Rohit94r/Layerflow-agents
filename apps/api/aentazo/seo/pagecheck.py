"""Deterministic page checks on HTML the crawl already fetched (no network, no model). Each function returns plain data:

    forms(html, url)             lead-capture QA: fields, labels, routing, spam guards + a synthetic test matrix
    tracking(html)               GA4 / GTM / legacy tags, duplicates, lead-event signals + an event spec
    perf_hints(html, url)        static lab hints that usually move LCP / CLS / blocking time (NOT field data)
    cro(html, url)               above-the-fold promise, CTA, proof, friction + a one-variable test plan
    indexability_row(...)        one row of the indexability matrix with a single verdict and its reasons

Everything says what it saw and what it could not see (static HTML, document order as a stand-in for "above the fold",
JavaScript-added content invisible). Findings use the standard shape added by aentazo.seo.guide.enrich()."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from aentazo.platform.extract import parse_html
from aentazo.services.canonical import canonicalize
from aentazo.services.htmlmeta import parse_page

Finding = dict[str, Any]


def _f(check: str, severity: str, evidence: str, fix: str | None = None) -> Finding:
    out: Finding = {"check": check, "severity": severity, "evidence": evidence}
    if fix:
        out["fix"] = fix
    return out


def _text(el: Any) -> str:
    return re.sub(r"\s+", " ", el.text_content() or "").strip()


# ------------------------------------------------------------------------------------------------ forms
ROUTERS = (
    ("hubspot", "HubSpot"), ("formspree", "Formspree"), ("typeform", "Typeform"), ("docs.google.com/forms", "Google Forms"),
    ("mailchimp", "Mailchimp"), ("list-manage.com", "Mailchimp"), ("netlify", "Netlify Forms"), ("getform", "Getform"),
    ("formsubmit", "FormSubmit"), ("web3forms", "Web3Forms"), ("zapier", "Zapier"), ("airtable", "Airtable"),
)
CAPTCHA_MARKERS = ("g-recaptcha", "h-captcha", "cf-turnstile", "grecaptcha", "hcaptcha", "turnstile")
HONEYPOT_RE = re.compile(r"honeypot|_gotcha|hp_|website_url|leave.?blank|do.?not.?fill", re.I)
SKIP_TYPES = {"hidden", "submit", "button", "image", "reset", "checkbox", "radio", "file"}
SEARCH_HINT = re.compile(r"search|query|find", re.I)
PII_NAME = re.compile(r"email|phone|tel|mobile|name|message|address", re.I)


def _label_for(tree: Any, field: Any, form: Any) -> bool:
    if (field.get("aria-label") or "").strip() or (field.get("aria-labelledby") or "").strip() or (field.get("title") or "").strip():
        return True
    fid = field.get("id")
    if fid and form.xpath(f'.//label[@for="{fid}"]'):
        return True
    return any(True for a in field.iterancestors("label"))


def _is_honeypot(x: Any) -> bool:
    hidden = "display:none" in (x.get("style") or "").replace(" ", "") or x.get("tabindex") == "-1" or x.get("aria-hidden") == "true"
    return bool(HONEYPOT_RE.search(x.get("name") or x.get("id") or "")) and hidden


def forms(html: str, url: str) -> dict[str, Any]:
    """{forms: [...], findings: [...], test_matrix: [...]}. Search forms and forms without data fields are ignored."""
    tree = parse_html(html)
    out_forms: list[dict[str, Any]] = []
    findings: list[Finding] = []
    for i, form in enumerate(tree.xpath("//form")):
        all_fields = [x for x in form.xpath(".//input|.//select|.//textarea") if (x.get("type") or "text").lower() not in SKIP_TYPES]
        honeypots = [x for x in all_fields if _is_honeypot(x)]
        fields = [x for x in all_fields if x not in honeypots]  # honeypots are invisible to people: not fields to label or count
        types = {(x.get("type") or "text").lower() for x in fields}
        names = " ".join((x.get("name") or "") + " " + (x.get("placeholder") or "") for x in fields)
        if not fields or (form.get("role") or "").lower() == "search" or (types <= {"search", "text"} and len(fields) == 1 and SEARCH_HINT.search(names)):
            continue
        action = (form.get("action") or "").strip()
        method = (form.get("method") or "get").lower()
        html_lower = (form.get("class") or "") + " " + (form.get("id") or "") + " " + action
        routing, router = "unknown (handled by JavaScript or the page itself)", None
        if action and not action.startswith(("#", "javascript:")):
            absolute = urljoin(url, action)
            same_site = (urlsplit(absolute).hostname or "").removeprefix("www.") == (urlsplit(url).hostname or "").removeprefix("www.")
            router = next((label for key, label in ROUTERS if key in absolute.lower()), None)
            routing = f"native post to your own site ({absolute})" if same_site else f"third-party: {router or urlsplit(absolute).hostname}"
        elif form.get("data-netlify") is not None:
            routing, router = "Netlify Forms", "Netlify Forms"
        elif "w-form" in html_lower or form.get("data-name") is not None:
            routing, router = "Webflow Forms (Webflow stores the submission and can email/webhook it)", "Webflow Forms"
        elif "wpcf7" in html_lower or "wpcf7" in (form.getparent().get("class") or "" if form.getparent() is not None else ""):
            routing, router = "WordPress: Contact Form 7", "Contact Form 7"
        elif "gform" in html_lower or "wpforms" in html_lower:
            routing, router = "WordPress form plugin", "WordPress form plugin"
        bare = [x for x in fields if not _label_for(tree, x, form)]
        unlabeled = [x.get("name") or x.get("id") or x.get("type") or "field" for x in bare]
        placeholder_only = [x for x in bare if x.get("placeholder")]
        required = sum(1 for x in fields if x.get("required") is not None or (x.get("aria-required") or "") == "true")
        raw = etree_string(form)
        has_captcha = any(m in raw.lower() for m in CAPTCHA_MARKERS) or any(m in html.lower() for m in CAPTCHA_MARKERS)
        has_honeypot = bool(honeypots) or any(HONEYPOT_RE.search(x.get("name") or "") and (x.get("type") or "") == "hidden" for x in form.xpath(".//input"))
        email_as_text = [x.get("name") or x.get("id") or "email" for x in fields if (x.get("type") or "text").lower() == "text" and re.search(r"e-?mail", (x.get("name") or "") + (x.get("id") or ""), re.I)]
        tel_as_text = [x.get("name") or x.get("id") or "phone" for x in fields if (x.get("type") or "text").lower() == "text" and re.search(r"phone|mobile|tel", (x.get("name") or "") + (x.get("id") or ""), re.I)]
        row = {"index": i + 1, "id": form.get("id") or form.get("name") or f"form-{i + 1}", "method": method, "action": action or None, "routing": routing,
               "router": router, "fields": len(fields), "required_fields": required, "unlabeled_fields": unlabeled[:8],
               "spam_guard": "captcha" if has_captcha else "honeypot" if has_honeypot else "none seen", "page": url}
        out_forms.append(row)
        if unlabeled:
            extra = f" ({len(placeholder_only)} rely on a placeholder, which disappears while typing)" if placeholder_only else ""
            findings.append(_f("form_no_labels", "major" if len(unlabeled) == len(fields) else "minor",
                               f"form {row['id']}: {len(unlabeled)} of {len(fields)} field(s) have no label or aria-label: {', '.join(unlabeled[:5])}{extra}",
                               "Give every field a visible <label for> (or aria-label)."))
        if method == "get" and PII_NAME.search(names):
            findings.append(_f("form_get_method", "major", f"form {row['id']} uses method GET with personal fields ({names.strip()[:80]}): entered values end up in the URL and logs",
                               "Use method POST."))
        if not (has_captcha or has_honeypot):
            findings.append(_f("form_no_spam_guard", "minor", f"form {row['id']}: no captcha or honeypot field seen in the HTML",
                               "Add a honeypot field and/or a captcha / Turnstile."))
        if email_as_text or tel_as_text:
            findings.append(_f("form_input_types", "minor", "text inputs used for " + ", ".join([f"email ({n})" for n in email_as_text[:2]] + [f"phone ({n})" for n in tel_as_text[:2]]),
                               'Use type="email" / type="tel" and autocomplete attributes.'))
        if len(fields) > 6:
            findings.append(_f("form_many_fields", "minor", f"form {row['id']} has {len(fields)} fields ({required} required)", "Ask only what you need to follow up; move the rest to the next step."))
        if routing.startswith("unknown"):
            findings.append(_f("form_no_action", "minor", f"form {row['id']} has no action URL: it is submitted by JavaScript, so where the lead goes cannot be read from the page",
                               "Confirm the destination (email / CRM / webhook) with a real test submission."))
    return {"forms": out_forms, "findings": findings, "test_matrix": test_matrix(out_forms)}


def etree_string(el: Any) -> str:
    from lxml import etree

    try:
        return etree.tostring(el, encoding="unicode")
    except Exception:
        return ""


def test_matrix(form_rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """The synthetic submissions to run by hand or by an agent with browser access. Downstream receipt is its own column:
    a thank-you page is not proof the lead arrived."""
    rows: list[dict[str, str]] = []
    for f in form_rows:
        base = f"{f['page']} · {f['id']}"
        rows += [
            {"form": base, "case": "valid", "input": "All fields valid (use a test address you control)", "expect": "Confirmation shown; one submission recorded; lead arrives downstream once (email/CRM/webhook)", "verify_downstream": "yes"},
            {"form": base, "case": "required_missing", "input": "Leave each required field empty, one at a time", "expect": "Blocked with a message naming the field; nothing sent", "verify_downstream": "no row created"},
            {"form": base, "case": "invalid_format", "input": "Bad email (a@b), phone with letters", "expect": "Rejected with a clear message", "verify_downstream": "no row created"},
            {"form": base, "case": "spam", "input": f"Fill the honeypot / submit in under 2 seconds / paste links ({f['spam_guard']} now)", "expect": "Rejected silently or flagged as spam; not counted as a lead", "verify_downstream": "no row, or marked spam"},
            {"form": base, "case": "double_submit", "input": "Click submit twice quickly", "expect": "One lead, one conversion event", "verify_downstream": "exactly one row"},
            {"form": base, "case": "mobile", "input": "390×844 viewport, on-screen keyboard", "expect": "Fields not hidden by the keyboard; correct keyboard per field; button reachable", "verify_downstream": "yes"},
            {"form": base, "case": "server_failure", "input": "Block the endpoint (offline / DevTools block)", "expect": "Visible error and the typed data is kept; no success message", "verify_downstream": "no row; no conversion event"},
        ]
    return rows


# ------------------------------------------------------------------------------------------------ tracking
GA4_ID = re.compile(r"\bG-[A-Z0-9]{6,12}\b")
GTM_ID = re.compile(r"\bGTM-[A-Z0-9]{4,10}\b")
UA_ID = re.compile(r"\bUA-\d{4,10}-\d{1,3}\b")
LEAD_EVENTS = ("generate_lead", "form_submit", "form_start", "contact", "sign_up", "lead")


def tracking(html: str) -> dict[str, Any]:
    """{ga4_ids, gtm_ids, ua_ids, lead_events, findings, spec}. Counts how many times each tag is LOADED or CONFIGURED."""
    tree = parse_html(html)
    scripts = tree.xpath("//script")
    srcs = [(s.get("src") or "") for s in scripts]
    inline = "\n".join((s.text or "") for s in scripts if not s.get("src"))
    ga4_loads = [m for src in srcs if "googletagmanager.com/gtag/js" in src for m in GA4_ID.findall(src)]
    ga4_cfg = re.findall(r"gtag\(\s*['\"]config['\"]\s*,\s*['\"](G-[A-Z0-9]{6,12})['\"]", inline)
    gtm_ids = [m for src in srcs if "googletagmanager.com/gtm.js" in src for m in GTM_ID.findall(src)]
    if "googletagmanager.com/gtm.js" in inline:  # the standard snippet loads it from inline code
        gtm_ids += GTM_ID.findall(inline)
    gtm_noscript = len(tree.xpath('//noscript//iframe[contains(@src,"googletagmanager.com/ns.html")]'))
    ua_ids = sorted(set(UA_ID.findall(inline + " ".join(srcs))))
    lead_hits = {e: len(re.findall(rf"['\"]{e}['\"]", inline)) for e in LEAD_EVENTS}
    lead_hits = {e: n for e, n in lead_hits.items() if n}
    findings: list[Finding] = []
    ga4_all = sorted(set(ga4_loads + ga4_cfg))
    if not (ga4_all or gtm_ids or ua_ids or "analytics.js" in " ".join(srcs) or "plausible" in " ".join(srcs) or "posthog" in " ".join(srcs).lower()):
        findings.append(_f("no_analytics", "minor", "no GA4, GTM or other known analytics tag in the HTML", "Install one GA4 (gtag) or GTM snippet on every page."))
    if ua_ids:
        findings.append(_f("legacy_analytics", "major", "Universal Analytics tag " + ", ".join(ua_ids) + " (stopped collecting data in 2023)", "Replace with a GA4 G- tag or GTM."))
    dup_cfg = sorted({i for i in ga4_cfg if ga4_cfg.count(i) > 1})
    dup_load = sorted({i for i in ga4_loads if ga4_loads.count(i) > 1})
    dup_gtm = sorted({i for i in gtm_ids if gtm_ids.count(i) > 1})
    if dup_cfg or dup_load or dup_gtm:
        findings.append(_f("duplicate_tracking", "major", "tag loaded or configured more than once: " + ", ".join(dup_cfg + dup_load + dup_gtm) + ": events and page views count twice",
                           "Keep one snippet per property."))
    if ga4_all and gtm_ids:
        findings.append(_f("tracking_overlap", "minor", f"GA4 ({', '.join(ga4_all[:2])}) is on the page and so is GTM ({', '.join(gtm_ids[:2])}): page views double if the container also fires a GA4 config tag",
                           "Open the GTM container; fire GA4 from one place only."))
    spec = event_spec()
    return {"ga4_ids": ga4_all, "gtm_ids": sorted(set(gtm_ids)), "gtm_noscript": gtm_noscript, "ua_ids": ua_ids, "lead_events": lead_hits,
            "findings": findings, "spec": spec}


def event_spec() -> dict[str, Any]:
    """The lead-tracking contract the site should follow (what a conversion is, and how not to double count it)."""
    return {
        "conversion": "A lead is counted once, only after the submission is confirmed (thank-you page or the form's success callback). Clicking submit, or seeing the form, is not a lead.",
        "events": [
            {"name": "form_start", "when": "first interaction with a field", "params": ["form_id", "page_path"], "key_event": False},
            {"name": "form_submit_attempt", "when": "submit clicked (optional, for drop-off)", "params": ["form_id", "page_path"], "key_event": False},
            {"name": "generate_lead", "when": "server or success callback confirms receipt", "params": ["form_id", "page_path", "lead_source"], "key_event": True},
        ],
        "dedupe": ["Fire generate_lead from ONE place (page code or GTM, not both).", "Guard against refresh and back on the thank-you page (sessionStorage flag or a one-time token).",
                   "Ignore the spam/honeypot path: no event when the submission was rejected."],
        "privacy": "Never send names, emails, phone numbers or free text as event parameters.",
        "validation": [
            {"case": "success", "expect": "exactly one generate_lead in GA4 DebugView"},
            {"case": "failure (endpoint blocked)", "expect": "no generate_lead; error visible to the visitor"},
            {"case": "retry after failure", "expect": "one generate_lead when it finally succeeds"},
            {"case": "refresh on thank-you page", "expect": "no second event"},
        ],
        "reconcile": "Compare three numbers weekly: form submissions received (CRM/email) vs generate_lead events vs GA4 key events. A gap means lost leads or broken tracking.",
    }


def lead_event_findings(trk: dict[str, Any], has_forms: bool) -> list[Finding]:
    if has_forms and not trk["lead_events"] and not trk["gtm_ids"]:
        return [_f("no_lead_event", "minor", "the page has a lead form but no generate_lead / form_submit event in its scripts and no GTM container that could send one",
                   "Fire generate_lead after a confirmed submission (see the event spec).")]
    return []


# ------------------------------------------------------------------------------------------------ performance (static lab hints)
BIG_HOSTS = ("youtube.com", "youtube-nocookie.com", "player.vimeo.com", "google.com/maps", "maps.google", "calendly.com", "typeform.com")


def perf_hints(html: str, url: str) -> dict[str, Any]:
    """Static hints with their evidence source stated. Not field data and not a score: no CWV outcome is promised."""
    tree = parse_html(html)
    findings: list[Finding] = []
    head_scripts = [s for s in tree.xpath("//head//script[@src]") if s.get("async") is None and s.get("defer") is None and (s.get("type") or "").lower() != "module"]
    if head_scripts:
        findings.append(_f("render_blocking_scripts", "major" if len(head_scripts) > 2 else "minor",
                           f"{len(head_scripts)} script(s) in <head> without async/defer: " + ", ".join(urlsplit(s.get('src') or '').path.rsplit('/', 1)[-1][:30] or s.get('src') for s in head_scripts[:3]),
                           "Add defer (or async) to scripts not needed before first paint."))
    imgs = tree.xpath("//img[@src or @data-src]")
    no_dim = [i for i in imgs if not (i.get("width") and i.get("height")) and "aspect-ratio" not in (i.get("style") or "")]
    if len(no_dim) >= 2 or (imgs and len(no_dim) / len(imgs) > 0.5 and len(no_dim) >= 1):
        findings.append(_f("no_image_dimensions", "minor", f"{len(no_dim)} of {len(imgs)} image(s) have no width and height: the page can shift as they load (CLS risk)",
                           "Set width and height (or aspect-ratio) on images."))
    body_imgs = [i for i in imgs if i.xpath("ancestor::body")]
    hero = next((i for i in body_imgs if int(re.sub(r"\D", "", i.get("width") or "0") or 0) >= 300 or not i.get("width")), None)
    if hero is not None and (hero.get("loading") or "").lower() == "lazy":
        findings.append(_f("lcp_image_lazy", "major", f"the first large image ({(hero.get('src') or hero.get('data-src') or '')[:80]}) has loading=lazy: it is probably the LCP element and is being delayed",
                           'Remove loading="lazy" on it and add fetchpriority="high".'))
    fonts = [l.get("href") or "" for l in tree.xpath("//link[@href]") if "fonts.googleapis.com" in (l.get("href") or "")]
    no_swap = [h for h in fonts if "display=" not in h]
    if no_swap:
        findings.append(_f("font_display", "minor", f"{len(no_swap)} Google Fonts stylesheet(s) without display=swap: text can stay invisible while the font loads", "Add &display=swap."))
    embeds = [f for f in tree.xpath("//iframe[@src]") if any(h in (f.get("src") or "") for h in BIG_HOSTS) and (f.get("loading") or "").lower() != "lazy"]
    if embeds:
        findings.append(_f("embed_not_lazy", "minor", f"{len(embeds)} embed(s) not lazy-loaded: " + ", ".join(urlsplit(e.get('src') or '').hostname or '' for e in embeds[:3]), 'Add loading="lazy".'))
    own = (urlsplit(url).hostname or "").removeprefix("www.")
    hosts = sorted({(urlsplit(urljoin(url, s.get("src") or "")).hostname or "") for s in tree.xpath("//script[@src]")} - {""})
    third = [h for h in hosts if not h.removeprefix("www.").endswith(own)]
    if len(third) >= 6:
        findings.append(_f("heavy_third_party", "minor", f"scripts from {len(third)} other hosts: " + ", ".join(third[:6]), "Remove unused tags; load the rest after interaction."))
    if not tree.xpath('//meta[@name="viewport"]'):
        findings.append(_f("no_viewport", "major", 'no <meta name="viewport">: phones render the page as a shrunken desktop page', 'Add <meta name="viewport" content="width=device-width, initial-scale=1">.'))
    return {"findings": findings, "evidence_source": "static HTML read (lab hint). Field data (CrUX) and real timings are not part of this check."}


def ingest_lighthouse(report: dict[str, Any]) -> dict[str, Any]:
    """Reads a PageSpeed Insights API response or a Lighthouse JSON: keeps field vs lab apart, names the evidence source, and
    returns metrics + prioritised, above-the-fold-first fixes + a re-test checklist. No CWV improvement is promised."""
    lh = report.get("lighthouseResult") or report
    audits = lh.get("audits") or {}
    field = (report.get("loadingExperience") or {}).get("metrics") or {}

    def lab(key: str) -> float | None:
        v = (audits.get(key) or {}).get("numericValue")
        return round(float(v), 3) if isinstance(v, int | float) else None

    lab_m = {"lcp_ms": lab("largest-contentful-paint"), "cls": lab("cumulative-layout-shift"), "tbt_ms": lab("total-blocking-time"), "fcp_ms": lab("first-contentful-paint")}
    field_m = {k: (v or {}).get("percentile") for k, v in {"lcp_ms": field.get("LARGEST_CONTENTFUL_PAINT_MS"), "cls_x100": field.get("CUMULATIVE_LAYOUT_SHIFT_SCORE"),
                                                           "inp_ms": field.get("INTERACTION_TO_NEXT_PAINT")}.items()}
    order = ("largest-contentful-paint-element", "render-blocking-resources", "uses-optimized-images", "unsized-images", "font-display",
             "unused-javascript", "third-party-summary", "lcp-lazy-loaded", "offscreen-images")
    fixes = []
    for key in order:
        a = audits.get(key) or {}
        if a.get("score") is not None and a["score"] < 0.9:
            fixes.append({"audit": key, "title": a.get("title"), "evidence": (a.get("displayValue") or a.get("description") or "")[:160], "priority": "P1" if len(fixes) < 2 else "P2"})
    return {"evidence_source": "PageSpeed Insights / Lighthouse report provided" + (" (includes CrUX field data)" if field else " (lab only: no field data in this report)"),
            "lab": lab_m, "field": field_m if field else None, "fixes": fixes[:6],
            "retest": ["Re-run the same URL on the same device profile 3 times and compare the median", "Check field data again only after ~28 days (CrUX window)",
                       "Confirm the fix did not change layout (CLS) or hide content"],
            "outcome": "These fixes remove measured problems; they make no claim about your Core Web Vitals assessment."}


# ------------------------------------------------------------------------------------------------ CRO
CTA_VERBS = re.compile(r"\b(get|start|book|buy|contact|request|try|sign ?up|download|schedule|call|quote|demo|apply|join|subscribe|order|shop|enquire|inquire|talk|reserve|register)\b", re.I)
VAGUE = {"submit", "click here", "learn more", "read more", "more", "here", "go", "send", "ok"}
PROOF_RE = re.compile(r"testimonial|review|rating|trusted|customers|clients|case[- ]stud|logos?|award|certified|as seen", re.I)


def _is_landing(tree: Any, url: str) -> bool:
    return urlsplit(url).path in ("", "/") or bool(tree.xpath("//form")) or bool(_ctas(tree))


def _ctas(tree: Any) -> list[tuple[int, str, Any]]:
    out = []
    for idx, el in enumerate(tree.xpath("//a[@href]|//button|//input[@type='submit']")):
        label = _text(el) or (el.get("value") or "") or (el.get("aria-label") or "")
        if not label:
            continue
        cls = (el.get("class") or "").lower()
        if CTA_VERBS.search(label) or label.lower().strip() in VAGUE or "btn" in cls or "button" in cls or el.tag == "button" or el.get("type") == "submit":
            out.append((idx, label.strip(), el))
    return out


def cro(html: str, url: str) -> dict[str, Any]:
    """Structure of the promise, proof and call to action + one test. Judgement calls are marked as such."""
    tree = parse_html(html)
    if not _is_landing(tree, url):
        return {"applicable": False, "findings": [], "test_plan": None}
    meta = parse_page(html, url)
    findings: list[Finding] = []
    h1 = meta.h1[0] if meta.h1 else ""
    sub = ""
    h1_el = tree.xpath("//h1")
    if h1_el:
        nxt = h1_el[0].getnext()
        sub = _text(nxt) if nxt is not None else ""
    if not h1 or len(h1.split()) > 16 or not sub:
        findings.append(_f("weak_promise", "minor", f"H1: '{h1[:80]}'" + (f" · supporting line: '{sub[:80]}'" if sub else " · no supporting line under the H1") + (f" · H1 is {len(h1.split())} words" if h1 and len(h1.split()) > 16 else ""),
                           "One H1 that states the offer, plus one line on who it is for and the outcome."))
    ctas = _ctas(tree)
    total_el = max(1, len(tree.xpath("//a[@href]|//button|//input[@type='submit']")))
    verb_ctas = [c for c in ctas if CTA_VERBS.search(c[1])]
    early = [c for c in verb_ctas if c[0] / total_el <= 0.35]
    if not early:
        findings.append(_f("no_primary_cta", "major" if not verb_ctas else "minor",
                           "no action button/link with a clear verb in the first third of the page" if verb_ctas else "no action button/link with a clear verb (get, book, start, contact…) found",
                           "Put one primary action in the first screen."))
    vague = [c[1] for c in ctas if c[1].lower().strip() in VAGUE]
    if vague:
        findings.append(_f("vague_cta", "minor", f"{len(vague)} button(s) with generic text: " + ", ".join(sorted(set(v.lower() for v in vague))[:4]), "Say what happens next."))
    raw = html.lower()
    proof = bool(tree.xpath("//*[@class or @id][contains(translate(@class,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'testimonial') or contains(translate(@id,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'testimonial')]")) \
        or "aggregaterating" in raw or '"review"' in raw or bool(PROOF_RE.search(" ".join(_text(h) for h in tree.xpath("//h1|//h2|//h3"))))
    if not proof:
        findings.append(_f("no_social_proof", "minor", "no testimonial, rating, review or customer-logo section found in headings, classes or structured data", "Add proof near the main CTA."))
    form_rows = forms(html, url)["forms"]
    plan = test_plan(findings, ctas=bool(early), forms=form_rows)
    return {"applicable": True, "h1": h1, "supporting_line": sub, "cta_count": len(ctas), "primary_ctas": [c[1] for c in early[:3]], "findings": findings, "test_plan": plan,
            "evidence_source": "static HTML; 'first third of the page' is document order, not a rendered screenshot."}


def test_plan(findings: list[Finding], *, ctas: bool, forms: list[dict[str, Any]]) -> dict[str, Any]:
    """ONE variable to change, chosen by the strongest finding; with the guardrails that protect lead quality and access."""
    checks = {f["check"] for f in findings}
    if "no_primary_cta" in checks:
        var, hyp = "Primary CTA placement", "Adding a clear primary action in the first screen increases clicks on it"
    elif "vague_cta" in checks:
        var, hyp = "CTA button text", "Text that names the outcome gets more clicks than a generic label"
    elif "no_social_proof" in checks:
        var, hyp = "Proof next to the CTA", "A testimonial or rating beside the CTA raises completed submissions"
    elif "weak_promise" in checks:
        var, hyp = "Headline", "A headline that states the offer raises engagement with the CTA"
    elif forms and max(f["fields"] for f in forms) > 5:
        var, hyp = "Number of form fields", "Fewer fields raise completed submissions without lowering lead quality"
    else:
        var, hyp = "Headline", "A more specific headline raises engagement with the CTA"
    return {"change_one_variable": var, "hypothesis": hyp,
            "primary_metric": "confirmed form submissions per visitor (verified lead, not button clicks)",
            "guardrails": ["Lead quality: share of leads that qualify must not drop (compare in the CRM)", "Accessibility: contrast, labels and keyboard use must not get worse",
                           "Page speed must not regress (no heavy new script)", "Mobile and desktop reported separately"],
            "rules": ["Change only this one thing", "Run both versions at the same time", "Decide the stopping point in advance: do not stop at the first good-looking day", "Do not run another test on this page meanwhile"],
            "outcome": "A test measures one change; it does not promise a conversion lift."}


# ------------------------------------------------------------------------------------------------ indexability matrix
def indexability_row(url: str, *, status: int | None, final_url: str | None, html: str | None, blocked_by_robots: bool, in_sitemap: bool | None,
                     inbound: int | None, orphan_confidence: str | None = None) -> dict[str, Any]:
    """One row, one verdict. `verdict` is the single most important reason the page may not be indexed."""
    meta_robots = canonical = None
    canon_state = "unknown"
    reasons: list[str] = []
    if html and (status or 0) < 400:
        tree = parse_html(html)
        vals = [(el.get("content") or "").lower() for el in tree.xpath("//meta[@name]") if (el.get("name") or "").lower() in ("robots", "googlebot")]
        meta_robots = ", ".join(vals) or None
        canonical = parse_page(html, url).canonical
        if not canonical:
            canon_state = "missing"
        else:
            absolute = urljoin(url, canonical)
            canonical = absolute
            canon_state = "self" if canonicalize(absolute) == canonicalize(final_url or url) or canonicalize(absolute) == canonicalize(url) else "other"
    redirected = bool(final_url) and canonicalize(final_url) != canonicalize(url)
    if blocked_by_robots:
        verdict, reasons = "blocked_by_robots", ["robots.txt disallows this path for the crawler"]
    elif status is None:
        verdict, reasons = "unreachable", ["no response"]
    elif status >= 400:
        verdict, reasons = "http_error", [f"HTTP {status}"]
    elif redirected:
        verdict, reasons = "redirected", [f"redirects to {final_url}"]
    elif meta_robots and "noindex" in meta_robots:
        verdict, reasons = "noindex", [f"meta robots: {meta_robots}"]
    elif canon_state == "other":
        verdict, reasons = "canonicalized_elsewhere", [f"canonical points to {canonical}"]
    else:
        verdict = "indexable"
    notes = []
    if verdict == "indexable":
        if canon_state == "missing":
            notes.append("no canonical tag")
        if in_sitemap is False:
            notes.append("not in the sitemap")
        if inbound == 0:
            notes.append("no internal links point here" + (f" ({orphan_confidence})" if orphan_confidence else ""))
    notes.append("X-Robots-Tag response header not captured by the fetcher: check it if the page is missing from Google")
    return {"url": url, "status": status, "final_url": final_url, "robots_txt": "blocked" if blocked_by_robots else "allowed", "meta_robots": meta_robots,
            "canonical": canonical, "canonical_state": canon_state, "in_sitemap": in_sitemap, "inbound_links": inbound, "verdict": verdict, "reasons": reasons, "notes": notes}
