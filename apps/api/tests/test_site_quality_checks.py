"""Deterministic site-quality checks: platform playbooks, indexability matrix, redirects, internal-link action plan,
form QA, GA4/GTM tracking, static performance hints, CRO structure, Lighthouse ingest and the standard finding shape.
Pure functions on HTML strings: no network, no model."""

from __future__ import annotations

from aentazo.seo import guide, linking, pagecheck, redirects

URL = "https://shop.example.com/services"


def checks(findings):
    return {f["check"] for f in findings}


# ---- platform + standard finding shape
def test_platform_detection_and_where_to_apply():
    assert guide.detect_platform('<html data-wf-site="abc" data-wf-page="x"><body></body>') == "webflow"
    assert guide.detect_platform('<link href="/wp-content/themes/x/style.css">') == "wordpress"
    assert guide.detect_platform('<script src="/_next/static/chunks/a.js"></script>') == "nextjs"
    assert guide.detect_platform("<html><body>plain</body></html>") == "generic"
    f = guide.enrich({"check": "missing_meta", "severity": "major", "evidence": "no description"}, platform="webflow")
    assert "SEO Settings" in f["where"] and f["priority"] == "P2" and f["how_to_verify"] and f["assumption"]
    assert "says nothing about future rankings" in f["outcome"]
    generic = guide.enrich({"check": "missing_meta", "severity": "minor", "evidence": "x"})
    assert "meta name" in generic["where"]
    custom = guide.enrich({"check": "x", "severity": "minor", "evidence": "e", "where": "kept"})
    assert custom["where"] == "kept", "a check's own value is never overwritten"


# ---- forms
FORM_BAD = """<html><body><form action="https://formspree.io/f/abc" method="get">
<input name="email" placeholder="Email"><input name="phone" placeholder="Phone"><textarea name="message" placeholder="Message"></textarea>
<button>Submit</button></form></body></html>"""
FORM_GOOD = """<html><body><form action="/contact" method="post"><label for="e">Email</label><input id="e" type="email" name="email" required>
<label>Message <textarea name="message" required></textarea></label><input type="text" name="_gotcha" style="display:none" tabindex="-1">
<div class="g-recaptcha"></div><button>Send message</button></form></body></html>"""


def test_form_qa_flags_real_problems_with_evidence_and_builds_the_matrix():
    r = pagecheck.forms(FORM_BAD, URL)
    assert len(r["forms"]) == 1 and r["forms"][0]["router"] == "Formspree" and r["forms"][0]["routing"].startswith("third-party")
    assert {"form_no_labels", "form_get_method", "form_no_spam_guard"} <= checks(r["findings"])
    labels = next(f for f in r["findings"] if f["check"] == "form_no_labels")
    assert labels["severity"] == "major" and "placeholder" in labels["evidence"]
    cases = {t["case"] for t in r["test_matrix"]}
    assert {"valid", "required_missing", "invalid_format", "spam", "double_submit", "mobile", "server_failure"} == cases
    assert any(t["case"] == "valid" and "downstream" in t["expect"] for t in r["test_matrix"])


def test_a_good_form_and_a_search_box_raise_nothing():
    good = pagecheck.forms(FORM_GOOD, URL)
    assert good["findings"] == [] and good["forms"][0]["spam_guard"] == "captcha" and "native post" in good["forms"][0]["routing"]
    search = pagecheck.forms('<form role="search" action="/s"><input type="search" name="q"></form>', URL)
    assert search["forms"] == [] and search["test_matrix"] == []


def test_javascript_form_is_reported_as_unverifiable_not_broken():
    r = pagecheck.forms('<form><label>Email <input type="email" name="email"></label><button>Go</button></form>', URL)
    f = next(f for f in r["findings"] if f["check"] == "form_no_action")
    assert "JavaScript" in f["evidence"] and f["severity"] == "minor"


# ---- tracking
GTAG = '<script async src="https://www.googletagmanager.com/gtag/js?id=G-ABC123XYZ9"></script><script>gtag("config","G-ABC123XYZ9");</script>'


def test_tracking_detects_duplicates_legacy_and_overlap():
    dup = pagecheck.tracking(f"<html><head>{GTAG}{GTAG}</head></html>")
    assert dup["ga4_ids"] == ["G-ABC123XYZ9"] and "duplicate_tracking" in checks(dup["findings"])
    legacy = pagecheck.tracking("<script>ga('create','UA-123456-1','auto');</script>")
    assert "legacy_analytics" in checks(legacy["findings"]) and legacy["ua_ids"] == ["UA-123456-1"]
    gtm = '<script>(function(w,d,s,l,i){j.src="https://www.googletagmanager.com/gtm.js?id="+i;})(window,document,"script","dataLayer","GTM-ABCD12");</script>'
    both = pagecheck.tracking(f"<head>{GTAG}{gtm}</head>")
    assert both["gtm_ids"] == ["GTM-ABCD12"] and "tracking_overlap" in checks(both["findings"])
    clean = pagecheck.tracking(f"<head>{GTAG}</head>")
    assert clean["findings"] == [] and clean["ga4_ids"] == ["G-ABC123XYZ9"]


def test_lead_event_rule_and_the_event_spec():
    trk = pagecheck.tracking(f"<head>{GTAG}</head>")
    assert "no_lead_event" in checks(pagecheck.lead_event_findings(trk, True))
    assert pagecheck.lead_event_findings(trk, False) == []
    with_event = pagecheck.tracking(f"<head>{GTAG}</head><script>gtag('event','generate_lead');</script>")
    assert with_event["lead_events"] == {"generate_lead": 1} and pagecheck.lead_event_findings(with_event, True) == []
    spec = pagecheck.event_spec()
    assert "thank-you" in spec["conversion"] and "PII" not in spec["privacy"] and "emails" in spec["privacy"]
    assert {v["case"] for v in spec["validation"]} >= {"success", "failure (endpoint blocked)", "retry after failure"}


# ---- performance
PERF_BAD = """<html><head><script src="/a.js"></script><script src="/b.js"></script><script src="/c.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter" rel="stylesheet"></head><body>
<img src="/hero.jpg" loading="lazy"><img src="/b.jpg"><iframe src="https://www.youtube.com/embed/x"></iframe></body></html>"""


def test_perf_hints_say_where_the_evidence_comes_from():
    r = pagecheck.perf_hints(PERF_BAD, URL)
    assert {"render_blocking_scripts", "no_image_dimensions", "lcp_image_lazy", "font_display", "embed_not_lazy", "no_viewport"} <= checks(r["findings"])
    assert "not part of this check" in r["evidence_source"] and "static HTML" in r["evidence_source"]
    good = '<head><meta name="viewport" content="width=device-width"><script src="/a.js" defer></script></head><body><img src="/h.jpg" width="800" height="400"></body>'
    assert pagecheck.perf_hints(good, URL)["findings"] == []


def test_lighthouse_ingest_separates_field_from_lab_and_promises_nothing():
    report = {"lighthouseResult": {"audits": {"largest-contentful-paint": {"numericValue": 4100}, "cumulative-layout-shift": {"numericValue": 0.21},
                                              "render-blocking-resources": {"score": 0.3, "title": "Eliminate render-blocking resources", "displayValue": "Potential savings of 640 ms"},
                                              "unsized-images": {"score": 0.0, "title": "Image elements have no explicit width and height"}}},
              "loadingExperience": {"metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 3900}}}}
    r = pagecheck.ingest_lighthouse(report)
    assert r["lab"]["lcp_ms"] == 4100 and r["field"]["lcp_ms"] == 3900 and "field data" in r["evidence_source"]
    assert [f["audit"] for f in r["fixes"]] == ["render-blocking-resources", "unsized-images"] and r["fixes"][0]["priority"] == "P1"
    assert "no claim" in r["outcome"] and any("28 days" in x for x in r["retest"])
    lab_only = pagecheck.ingest_lighthouse({"audits": {}})
    assert lab_only["field"] is None and "lab only" in lab_only["evidence_source"]


# ---- CRO
CRO_BAD = '<html><body><h1>Welcome to our website where we do many different things for many different people in many places</h1><a href="/x" class="btn">Learn more</a><footer><a href="/c">Contact us</a></footer></body></html>'
CRO_GOOD = ('<html><body><h1>Same-day boiler repair in Pune</h1><p>Certified engineers, fixed prices.</p><a class="btn" href="/book">Book a repair</a>'
            '<section class="testimonials"><p>Great service</p></section></body></html>')


def test_cro_checks_structure_and_picks_one_variable():
    bad = pagecheck.cro(CRO_BAD, "https://x.com/")
    assert bad["applicable"] and {"weak_promise", "vague_cta", "no_social_proof"} <= checks(bad["findings"])
    plan = bad["test_plan"]
    assert plan["change_one_variable"] and "Change only this one thing" in plan["rules"]
    assert any("Lead quality" in g for g in plan["guardrails"]) and any("Accessibility" in g for g in plan["guardrails"])
    good = pagecheck.cro(CRO_GOOD, "https://x.com/")
    assert good["findings"] == [] and good["primary_ctas"] == ["Book a repair"]
    article = pagecheck.cro("<html><body><h1>History of boilers</h1><p>Text only.</p></body></html>", "https://x.com/blog/history")
    assert article["applicable"] is False, "a plain article is not a landing page"


# ---- indexability matrix
def test_indexability_matrix_gives_one_verdict_per_page():
    ok = pagecheck.indexability_row(URL, status=200, final_url=URL, html='<link rel="canonical" href="https://shop.example.com/services">', blocked_by_robots=False, in_sitemap=True, inbound=3)
    assert ok["verdict"] == "indexable" and ok["canonical_state"] == "self" and ok["robots_txt"] == "allowed"
    noindex = pagecheck.indexability_row(URL, status=200, final_url=URL, html='<meta name="robots" content="noindex,follow">', blocked_by_robots=False, in_sitemap=True, inbound=1)
    assert noindex["verdict"] == "noindex"
    other = pagecheck.indexability_row(URL, status=200, final_url=URL, html='<link rel="canonical" href="/other">', blocked_by_robots=False, in_sitemap=True, inbound=1)
    assert other["verdict"] == "canonicalized_elsewhere" and other["canonical"].endswith("/other")
    assert pagecheck.indexability_row(URL, status=200, final_url="https://shop.example.com/new", html="<p>x</p>", blocked_by_robots=False, in_sitemap=True, inbound=1)["verdict"] == "redirected"
    assert pagecheck.indexability_row(URL, status=None, final_url=None, html=None, blocked_by_robots=True, in_sitemap=True, inbound=0)["verdict"] == "blocked_by_robots"
    assert pagecheck.indexability_row(URL, status=404, final_url=URL, html=None, blocked_by_robots=False, in_sitemap=True, inbound=1)["verdict"] == "http_error"
    soft = pagecheck.indexability_row(URL, status=200, final_url=URL, html="<p>x</p>", blocked_by_robots=False, in_sitemap=False, inbound=0, orphan_confidence="not found in sample")
    assert soft["verdict"] == "indexable" and any("not in the sitemap" in n for n in soft["notes"]) and any("not found in sample" in n for n in soft["notes"])
    assert any("X-Robots-Tag" in n for n in ok["notes"]), "what the fetcher cannot see is stated"


# ---- redirects
def test_redirect_plan_matches_by_path_and_never_dumps_to_home():
    plan = redirects.plan_redirects(["https://a.com/old/btech-colleges-pune", "https://a.com/about-us", "https://a.com/zzz-unrelated"],
                                    ["https://a.com/btech-colleges-pune", "https://a.com/about-us", "https://a.com/contact"])
    by_from = {r["from"]: r for r in plan["map"]}
    assert by_from["https://a.com/about-us"]["confidence"] == "exact path" and by_from["https://a.com/old/btech-colleges-pune"]["to"].endswith("/btech-colleges-pune")
    assert plan["unmatched"][0]["from"] == "https://a.com/zzz-unrelated" and "410" in plan["unmatched"][0]["reason"]
    assert all(r["status"] == 301 for r in plan["map"]) and any("home page" in r for r in plan["rules"])
    assert "permanent: true" in redirects.rules_for("nextjs", plan) and "301 Redirects" in redirects.rules_for("webflow", plan)
    assert "rewrite" in redirects.rules_for("generic", plan)


def test_redirect_analysis_finds_chains_loops_temporary_and_dead_targets():
    obs = {
        "https://a.com/1": [{"url": "https://a.com/1", "status": 301}, {"url": "https://a.com/2", "status": 301}, {"url": "https://a.com/3", "status": 200}],
        "https://a.com/loop": [{"url": "https://a.com/loop", "status": 302}, {"url": "https://a.com/b", "status": 302}, {"url": "https://a.com/loop", "status": 302}],
        "https://a.com/tmp": [{"url": "https://a.com/tmp", "status": 302}, {"url": "https://a.com/new", "status": 200}],
        "https://a.com/dead": [{"url": "https://a.com/dead", "status": 301}, {"url": "https://a.com/gone", "status": 404}],
        "https://a.com/clean": [{"url": "https://a.com/clean", "status": 301}, {"url": "https://a.com/final", "status": 200}],
    }
    out = redirects.analyse(obs)
    by = {(f["check"], f["severity"]) for f in out}
    assert by == {("redirect_chain", "major"), ("redirect_chain", "critical"), ("redirected", "minor"), ("broken", "critical")}
    assert not any("clean" in f["evidence"] for f in out)


# ---- internal-link action plan
def test_link_action_plan_has_source_target_anchor_placement_risk_and_orphan_confidence():
    graph = {"https://a.com/": {"https://a.com/boilers"}, "https://a.com/boilers": set(), "https://a.com/boiler-repair-pune": set(), "https://a.com/boiler-guide": {"https://a.com/boilers"}}
    counts = linking.inbound(graph)
    targets = [{"url": "https://a.com/boiler-repair-pune", "title": "Boiler repair in Pune | Acme"}]
    rows = linking.action_plan(graph, targets=targets, inbound_counts=counts, crawled=4, listed=9)
    assert rows and all({"source_url", "target_url", "anchor", "placement", "reason", "risk", "orphan_confidence", "verify"} <= set(r) for r in rows)
    r0 = rows[0]
    assert r0["anchor"] == "Boiler repair in Pune" and r0["target_url"].endswith("boiler-repair-pune") and r0["source_url"] != r0["target_url"]
    assert r0["orphan_confidence"].startswith("not found in sample") and "4 of 9" in r0["orphan_confidence"] and "body text" in r0["placement"] + "body text"
    assert linking.orphan_confidence("u", crawled=9, listed=9).startswith("verified orphan")
    assert linking.action_plan(graph, targets=[{"url": "https://a.com/x", "title": "click here"}], inbound_counts=counts, crawled=4, listed=4) == [], "never plans a banned anchor"
