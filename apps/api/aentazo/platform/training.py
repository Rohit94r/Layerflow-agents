"""Train SEO Room: the server-side source of truth for "is this workspace trained well enough to run SEO?".

`compute_training` is a pure function over what the workspace saved (onboarding answers, brand kit, uploaded assets,
connections, automation, approved Brain memory). It returns every training item with a plain detail and a fix action,
the percentage, the blocking gaps and the advice list. Nothing here guesses: an item is done only when its value is
saved. The same result gates risky actions (Full SEO run, Autopilot, auto-publish) through `blockers`.

Critical items block a run: business name, primary keywords, crawl consent, location for a local business, and a
publishing connection. Everything else raises the score and the advice but never blocks."""

from __future__ import annotations

from typing import Any

from aentazo.platform.quality import min_score_from_settings

# connection kinds that can receive published articles (kept in sync with platform/connections.py by a test)
PUBLISH_KINDS = ("wordpress", "shopify", "webflow", "ghost", "wix", "nextjs", "webhook", "custom_api", "contentful", "framer")
GROUPS = [("business", "Business"), ("brand", "Brand & assets"), ("keywords", "Keywords"), ("location", "Location / GEO"),
          ("publishing", "Publishing"), ("measurement", "Measurement"), ("memory", "Agent memory")]

SETUP = "/settings/setup"
CONNECTIONS = "/connections"
BRAIN = "/brain"


def _text(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _list(v: Any) -> list[str]:
    return [x.strip() for x in v if isinstance(x, str) and x.strip()] if isinstance(v, list) else []


def _item(key: str, group: str, label: str, ok: bool, *, detail_ok: str, detail_missing: str, href: str, action: str, critical: bool = False,
          weight: int = 1, applies: bool = True, step: str | None = None) -> dict[str, Any]:
    return {"key": key, "group": group, "label": label, "ok": bool(ok), "critical": critical, "weight": weight, "applies": applies,
            "detail": detail_ok if ok else detail_missing, "fix": None if ok else {"label": action, "href": href, "step": step}}


def is_local_business(answers: dict[str, Any], profile: dict[str, Any] | None) -> bool:
    """A local / city-based business needs service areas. The profile read from the site decides when it has an opinion;
    otherwise the owner's own answers (business type or cities already given) do."""
    if isinstance(profile, dict) and profile.get("local") is True:
        return True
    btype = str(answers.get("business_type") or "").lower()
    return "local" in btype or ("service" in btype and bool(_list(answers.get("cities"))))


def compute_training(*, website: str | None, answers: dict[str, Any], profile: dict[str, Any] | None, asset_kinds: list[str],
                     connection_kinds: list[str], crawl_consent: bool, automation: dict[str, Any] | None, memory_count: int,
                     settings: dict[str, Any] | None = None) -> dict[str, Any]:
    a = answers or {}
    auto = automation or {}
    prof = profile or {}
    kit = prof.get("brand_kit") if isinstance(prof.get("brand_kit"), dict) else {}
    colors = kit.get("colors") if isinstance(kit.get("colors"), dict) else {}
    fonts = kit.get("fonts") if isinstance(kit.get("fonts"), dict) else {}
    local = is_local_business(a, prof)
    publish_connected = any(k in PUBLISH_KINDS for k in connection_kinds)
    kinds = list(asset_kinds)
    logo = "brand_logo" in kinds or bool((kit.get("logo") or {}).get("url"))
    photos = kinds.count("site_image") + len([x for x in prof.get("image_library") or [] if isinstance(x, dict)])
    templates_img, templates_blog = kinds.count("image_template"), kinds.count("blog_template")
    items: list[dict[str, Any]] = []
    add = items.append

    # Business
    add(_item("business_name", "business", "Business name", _text(a.get("business_name")), critical=True, weight=3, href=SETUP, action="Add business name",
              detail_ok=str(a.get("business_name") or ""), detail_missing="Tell the agents the name of your business.", step="business"))
    add(_item("website", "business", "Website", _text(website), critical=True, weight=2, href=SETUP, action="Add website",
              detail_ok=str(website or ""), detail_missing="Add the website the agents should work on.", step="business"))
    add(_item("category", "business", "Business category", _text(a.get("business_type")) or bool(_list(a.get("categories"))) or _text(prof.get("site_type")),
              href=SETUP, action="Add category", detail_ok=str(a.get("business_type") or ", ".join(_list(a.get("categories"))[:3]) or prof.get("site_type_label") or prof.get("site_type") or ""),
              detail_missing="Say what kind of business this is so content and schema match it.", step="business"))
    add(_item("services", "business", "Services / products", bool(_list(a.get("services")) or _list(a.get("product_types"))), weight=2, href=SETUP, action="Add services",
              detail_ok=", ".join((_list(a.get("services")) or _list(a.get("product_types")))[:4]), detail_missing="List what you sell so articles and pages are about it.", step="business"))
    add(_item("usp", "business", "What makes you different (USP)", _text(a.get("usp")), href=SETUP, action="Add your USP",
              detail_ok=str(a.get("usp") or "")[:120], detail_missing="One sentence on why a customer should pick you.", step="business"))
    add(_item("persona", "business", "Customer persona", _text(a.get("ideal_customer")) or bool(_list(a.get("audiences"))), weight=2, href=SETUP, action="Add persona",
              detail_ok=str(a.get("ideal_customer") or ", ".join(_list(a.get("audiences"))[:3]))[:120], detail_missing="Describe your ideal customer so articles match buyer intent.", step="audience"))
    add(_item("pain_points", "business", "Customer pain points", _text(a.get("pain_points")), href=SETUP, action="Add pain points",
              detail_ok=str(a.get("pain_points") or "")[:120], detail_missing="What problems do customers have before they find you?", step="audience"))
    add(_item("tone", "business", "Brand tone of voice", _text(a.get("tone")), href=SETUP, action="Choose a tone",
              detail_ok=str(a.get("tone") or ""), detail_missing="Pick how your writing should sound.", step="content"))
    add(_item("goals", "business", "Goals", bool(_list(a.get("goals"))), href=SETUP, action="Add goals",
              detail_ok=", ".join(_list(a.get("goals"))[:3]), detail_missing="What should SEO achieve (leads, sales, calls)?", step="audience"))

    # Brand & assets
    add(_item("logo", "brand", "Logo", logo, weight=2, href=SETUP, action="Upload logo", detail_ok="Logo saved: used on branded images and video.",
              detail_missing="Upload your logo so images and videos are on-brand, not generic.", step="brand"))
    add(_item("brand_colors", "brand", "Brand colours", _text(colors.get("primary")), href=SETUP, action="Add brand colours",
              detail_ok=f"Primary {colors.get('primary')}", detail_missing="Add your main brand colour (read from your site when possible).", step="brand"))
    add(_item("brand_fonts", "brand", "Brand fonts", _text(fonts.get("heading")) or _text(fonts.get("body")), href=SETUP, action="Add fonts",
              detail_ok=", ".join(f for f in (fonts.get("heading"), fonts.get("body")) if f), detail_missing="Add your heading/body fonts for branded images.", step="brand"))
    add(_item("photos", "brand", "Real site photos", photos >= 1, href=SETUP, action="Add photos", detail_ok=f"{photos} photo(s) available.",
              detail_missing="Upload photos of your business so the agents use real pictures instead of generic ones.", step="brand"))
    add(_item("image_templates", "brand", "Image templates", templates_img >= 1, href=SETUP, action="Add image template",
              detail_ok=f"{templates_img} template(s)", detail_missing="Upload a sample image style for blog pictures.", step="brand"))
    add(_item("blog_templates", "brand", "Blog templates", templates_blog >= 1, href=SETUP, action="Add blog sample",
              detail_ok=f"{templates_blog} sample(s)", detail_missing="Upload a sample post so the writer copies your structure and voice.", step="brand"))

    # Keywords
    add(_item("primary_keywords", "keywords", "Primary keywords", bool(_list(a.get("primary_keywords"))), critical=True, weight=3, href=SETUP, action="Add keywords",
              detail_ok=f"{len(_list(a.get('primary_keywords')))} primary keyword(s)", detail_missing="Add the 5-10 searches you want to be found for.", step="keywords"))
    add(_item("secondary_keywords", "keywords", "Secondary keywords", bool(_list(a.get("secondary_keywords"))), href=SETUP, action="Add secondary keywords",
              detail_ok=f"{len(_list(a.get('secondary_keywords')))} secondary keyword(s)", detail_missing="Add related searches for supporting articles.", step="keywords"))
    add(_item("avoid_keywords", "keywords", "Words to avoid", bool(_list(a.get("avoid_keywords")) or _list(a.get("avoid"))), href=SETUP, action="Add words to avoid",
              detail_ok="Saved: the writer and quality gate never use them.", detail_missing="List words or topics the agents must never use.", step="keywords"))
    add(_item("competitors", "keywords", "Competitors", bool(_list(a.get("competitors"))), href=SETUP, action="Add competitors",
              detail_ok=f"{len(_list(a.get('competitors')))} competitor(s)", detail_missing="Add competitor websites to find topic and link gaps.", step="keywords"))

    # Location / GEO
    has_geo = bool(_list(a.get("cities")) or _list(a.get("countries")) or _list(a.get("markets")))
    add(_item("service_areas", "location", "Countries / cities / service areas", has_geo, critical=local, weight=3 if local else 1, href=SETUP,
              action="Add locations", detail_ok=", ".join((_list(a.get("cities")) + _list(a.get("countries")) + _list(a.get("markets")))[:4]),
              detail_missing=("Your business is local: add the cities or areas you serve, or local and GEO pages cannot rank." if local
                              else "Add the countries or cities you want to be found in (optional for a non-local business)."), step="keywords"))
    add(_item("language", "location", "Language / market", bool(_list(a.get("languages"))), href=SETUP, action="Add language",
              detail_ok=", ".join(_list(a.get("languages"))[:3]), detail_missing="Say which language to write in.", step="keywords"))
    contacts = kit.get("contacts") if isinstance(kit.get("contacts"), dict) else {}
    nap = bool(contacts.get("address")) and bool(contacts.get("phones"))
    add(_item("local_signals", "location", "Local business signals (address + phone)", nap, applies=local, href=SETUP, action="Check contact details",
              detail_ok="Address and phone were read from your site: used for local schema and NAP checks.",
              detail_missing="Show your address and phone on the site so local schema and NAP consistency can be checked.", step="business"))

    # Publishing
    add(_item("publish_connection", "publishing", "Website / CMS connection", publish_connected, critical=True, weight=3, href=CONNECTIONS, action="Connect website",
              detail_ok="A publishing channel is connected.", detail_missing="Connect WordPress, Next.js, Ghost or a webhook so the agents know where to deliver."))
    approval_set = "approve_publish" in a or "auto_publish" in auto
    auto_publish = bool(auto.get("auto_publish")) if "auto_publish" in auto else (a.get("approve_publish") is False)
    threshold = min_score_from_settings(settings or {"automation": auto})
    add(_item("approval_mode", "publishing", "Approval mode", approval_set, href=SETUP, action="Choose approval mode",
              detail_ok=f"Auto-publish ON ({threshold}+ only)" if auto_publish else "Approval required before anything is published",
              detail_missing="Choose whether you approve each post or let high-scoring posts publish themselves.", step="publishing"))
    add(_item("schedule", "publishing", "Schedule / frequency", _text(a.get("publish_frequency")) or "frequency" in auto, href=SETUP, action="Set schedule",
              detail_ok=str(a.get("publish_frequency") or auto.get("frequency") or ""), detail_missing="Pick how often new posts should be created.", step="publishing"))

    # Measurement
    add(_item("crawl_consent", "measurement", "Crawl consent", crawl_consent, critical=True, weight=2, href=SETUP, action="Allow crawling",
              detail_ok="You allowed Aentazo to crawl your website.", detail_missing="Allow crawling so the audit can read your site.", step="consent"))
    add(_item("gsc", "measurement", "Google Search Console", "google_search_console" in connection_kinds, weight=2, href=CONNECTIONS, action="Connect Search Console",
              detail_ok="Search Console connected: real clicks and impressions are used.", detail_missing="Connect Search Console so advice uses real search data (read-only)."))
    add(_item("sitemap", "measurement", "Sitemap", _text(a.get("sitemap_url")), href=SETUP, action="Add sitemap URL",
              detail_ok=str(a.get("sitemap_url") or ""), detail_missing="Optional: add your sitemap URL so every page is found.", step="keywords"))

    # Memory
    add(_item("brain_memory", "memory", "Saved rules for the agents (Brain)", memory_count >= 1, href=BRAIN, action="Open Brain",
              detail_ok=f"{memory_count} approved memory item(s) shape every run.", detail_missing="Save rules and preferences the agents must always follow."))

    active = [i for i in items if i["applies"]]
    total_w = sum(i["weight"] for i in active) or 1
    pct = round(100 * sum(i["weight"] for i in active if i["ok"]) / total_w)
    blocking = [i for i in active if i["critical"] and not i["ok"]]
    groups = []
    for gkey, glabel in GROUPS:
        gi = [i for i in active if i["group"] == gkey]
        groups.append({"key": gkey, "label": glabel, "done": sum(1 for i in gi if i["ok"]), "total": len(gi)})
    return {"percent": pct, "status": "ready" if not blocking else "needs_training", "local_business": local, "items": items, "groups": groups,
            "blocking": [{"key": i["key"], "label": i["label"], "detail": i["detail"], "fix": i["fix"]} for i in blocking],
            "publish": {"auto_publish": auto_publish, "threshold": threshold,
                        "label": f"Auto-publish ON ({threshold}+ only)" if auto_publish else "Approval required"}}


def blockers(readiness: dict[str, Any], *, need_publish: bool = True) -> list[dict[str, Any]]:
    """The blocking gaps that stop a Full SEO run / Autopilot / auto-publish right now. A missing website connection is only a
    blocker when the run must publish."""
    return [b for b in readiness["blocking"] if need_publish or b["key"] != "publish_connection"]


def advice(readiness: dict[str, Any], *, held: int = 0, evidence: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """"What you need to rank next": ordered by impact, each with its effort and the screen that fixes it. Built only from what the
    workspace has (missing training, held content, connections). Never claims a ranking, indexing or citation."""
    ev = evidence or {}
    out: list[dict[str, Any]] = []

    def put(impact: str, effort: str, title: str, why: str, href: str, action: str) -> None:
        out.append({"impact": impact, "effort": effort, "title": title, "why": why, "fix": {"label": action, "href": href}})

    for b in readiness["blocking"]:
        put("critical", "low", f"Fix: {b['label']}", b["detail"], (b["fix"] or {}).get("href", SETUP), (b["fix"] or {}).get("label", "Fix"))
    missing = {i["key"] for i in readiness["items"] if i["applies"] and not i["ok"]}
    if held:
        put("high", "low", f"{held} article(s) held for review", "They scored below the auto-publish threshold or have no score. Open the quality breakdown, fix the failed checks, then Fix & rerun.",
            "/content", "Review held articles")
    if "gsc" in missing:
        put("high", "low", "Connect Google Search Console", "Without it, advice cannot use your real queries, clicks or indexing status.", CONNECTIONS, "Connect")
    if ev.get("backlinks") is False:
        put("medium", "low", "Connect a backlink data provider", "Backlink monitoring shows 'connection required' until DataForSEO is connected (your own key).", CONNECTIONS, "Connect")
    for key, title, why in (("persona", "Define your customer persona", "Articles match buyer intent only when the writer knows the buyer."),
                            ("logo", "Upload your logo", "Branded images and video need it; otherwise output looks generic."),
                            ("photos", "Add real photos", "Real photos beat generic images for trust and image SEO."),
                            ("secondary_keywords", "Add secondary keywords", "They feed supporting articles around your main topics."),
                            ("competitors", "Add competitors", "Needed for topic gaps and backlink prospects."),
                            ("usp", "Add what makes you different", "E-E-A-T and answer-engine summaries need a clear point of view."),
                            ("brain_memory", "Save rules in Brain", "Durable preferences keep every run consistent.")):
        if key in missing:
            put("high" if key in ("persona", "logo", "photos") else "medium", "low", title, why, BRAIN if key == "brain_memory" else SETUP, "Fix")
    if not out:
        put("medium", "low", "Run the Full SEO run and read the report", "Your room is trained. The report lists what changed and what to do next, with evidence.", "/teams/seo", "Open SEO room")
    order = {"critical": 0, "high": 1, "medium": 2}
    effort = {"low": 0, "medium": 1, "high": 2}
    return sorted(out, key=lambda x: (order[x["impact"]], effort[x["effort"]]))[:10]
