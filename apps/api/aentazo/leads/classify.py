"""Rule-based lead classification (deterministic, no model). It never touches score, category or breakdown.

business_model  : saas | agency | ecommerce | education | services | manufacturing | other | unknown
offering_type   : product | service | both | unknown
icp_fit         : strong (every configured criterion matches) | partial | none | unknown (no information: never guessed)
buyer_role      : decision_maker | influencer | user | unknown
budget_fit      : fit | below | unknown     timeline_fit : fit | late | unknown
Every decision is listed in `rules` ("business_model:saas<-software,cloud") so it can be explained."""

from __future__ import annotations

import re
from typing import Any

from aentazo.leads.normalize import PERSONAL_DOMAINS, email_domain, normalize_email, website_domain
from aentazo.leads.scoring import parse_budget, parse_timeline_days

MODELS = ("saas", "agency", "ecommerce", "education", "services", "manufacturing", "other")
BUSINESS_KEYWORDS: dict[str, tuple[str, ...]] = {
    "saas": ("saas", "software", "cloud", "platform", "api", "web app", "mobile app", "subscription", "dashboard", "crm", "erp", "our platform", "sign up", "api access", "pricing plans"),
    "agency": ("agency", "marketing agency", "digital marketing", "seo", "branding", "advertising", "creative studio", "design studio",
               "web design", "pr firm"),
    "ecommerce": ("ecommerce", "e-commerce", "online store", "online shop", "webshop", "shopify", "add to cart", "marketplace", "retail"),
    "education": ("college", "university", "school", "institute", "academy", "coaching", "edtech", "education", "training institute",
                  "admission", "courses"),
    "services": ("consulting", "consultancy", "clinic", "hospital", "dental", "law firm", "legal", "accounting", "chartered accountant",
                 "real estate", "salon", "repair", "logistics", "staffing", "recruitment", "hotel", "restaurant", "services", "we help companies", "custom development", "professional services"),
    "manufacturing": ("manufacturer", "manufacturing", "factory", "fabrication", "industrial", "oem", "machinery", "foundry", "plant"),
}
PRODUCT_WORDS = ("product", "products", "shop", "store", "buy", "inventory", "retail", "devices", "hardware", "saas", "software",
                 "platform", "app", "manufacturer", "manufacturing", "our platform", "subscription", "sign up", "api access", "pricing plans", "dashboard")
SERVICE_WORDS = ("service", "services", "consulting", "consultancy", "agency", "clinic", "outsourcing", "freelance", "maintenance",
                 "repair", "coaching", "training", "solutions provider", "staffing", "we help companies", "custom development", "professional services")
IMPLIED_OFFERING = {"saas": "product", "ecommerce": "product", "manufacturing": "product", "agency": "service", "services": "service",
                    "education": "service"}
INFLUENCER_WORDS = ("manager", "senior", "lead", "coordinator", "consultant", "advisor", "adviser", "architect", "supervisor", "executive")
USER_WORDS = ("student", "intern", "engineer", "developer", "analyst", "associate", "assistant", "trainee", "designer", "support")
DEFAULT_DECISION_ROLES = ("founder", "co-founder", "ceo", "owner", "director", "head", "vp", "principal", "dean", "partner", "managing")


def _norm(s: Any) -> str:
    return re.sub(r"[^a-z0-9+]+", " ", str(s or "").lower().replace("-", " ").replace("e commerce", "ecommerce")).strip()


def _has(text: str, kw: str) -> bool:
    k = _norm(kw)
    return bool(k) and re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", text) is not None


def _blob(parts: list[Any]) -> str:
    return _norm(" ".join(str(p) for p in parts if p))


def _domain_words(d: dict[str, Any]) -> str:
    dom = website_domain(d.get("website")) or ""
    mail = email_domain(normalize_email(d.get("email"))) or ""
    if mail in PERSONAL_DOMAINS:
        mail = ""
    return " ".join(x.rsplit(".", 1)[0].replace(".", " ") for x in (dom, mail) if x)


def classify(d: dict[str, Any], *, icp_industries: list[str] | None = None, icp_business_models: list[str] | None = None,
             decision_roles: list[str] | None = None, budget_threshold: float | None = None, max_timeline_days: int | float | None = None,
             text: str = "") -> dict[str, Any]:
    """Pure: the lead's data (+ the page text snippet already on the item) -> classification dict (plus `rules`)."""
    rules: list[str] = []
    snippet = _blob([text, d.get("evidence"), d.get("message")])
    own = _blob([d.get("company"), d.get("industry"), d.get("course"), _domain_words(d)])
    haystack = f"{own} {snippet}".strip()

    # business model: the model with the most distinct keyword hits; ties go to the fixed MODELS order
    hits = {m: [kw for kw in kws if _has(haystack, kw)] for m, kws in BUSINESS_KEYWORDS.items()}
    best = max(MODELS[:-1], key=lambda m: (len(hits[m]), -MODELS.index(m)))
    if hits[best]:
        model = best
        rules.append(f"business_model:{model}<-{','.join(hits[best][:4])}")
    elif haystack:
        model = "other"
        rules.append("business_model:other<-no keyword matched")
    else:
        model = "unknown"
        rules.append("business_model:unknown<-no company, industry or text")

    prod = [w for w in PRODUCT_WORDS if _has(haystack, w)]
    serv = [w for w in SERVICE_WORDS if _has(haystack, w)]
    if prod and serv:
        offering = "both"
        rules.append(f"offering_type:both<-{prod[0]},{serv[0]}")
    elif prod:
        offering = "product"
        rules.append(f"offering_type:product<-{prod[0]}")
    elif serv:
        offering = "service"
        rules.append(f"offering_type:service<-{serv[0]}")
    elif model in IMPLIED_OFFERING:
        offering = IMPLIED_OFFERING[model]
        rules.append(f"offering_type:{offering}<-business_model {model}")
    else:
        offering = "unknown"

    # ICP fit against the configured criteria only
    wanted_ind = [_norm(x) for x in (icp_industries or []) if _norm(x)]
    wanted_mod = [_norm(x) for x in (icp_business_models or []) if _norm(x)]
    verdicts: list[bool | None] = []
    if wanted_ind:
        matched = [w for w in wanted_ind if _has(haystack, w)]
        if matched:
            verdicts.append(True)
            rules.append(f"icp_industry:match<-{matched[0]}")
        elif _norm(d.get("industry")):
            verdicts.append(False)
            rules.append("icp_industry:no match")
        else:
            verdicts.append(None)
            rules.append("icp_industry:unknown<-no industry")
    if wanted_mod:
        if model in ("unknown", "other"):
            verdicts.append(None)
            rules.append(f"icp_model:unknown<-business model {model}")
        elif model in wanted_mod:
            verdicts.append(True)
            rules.append(f"icp_model:match<-{model}")
        else:
            verdicts.append(False)
            rules.append(f"icp_model:no match<-{model}")
    if not verdicts:
        fit = "unknown"
        rules.append("icp_fit:unknown<-no ICP criteria configured")
    elif all(v is True for v in verdicts):
        fit = "strong"
    elif any(v is True for v in verdicts):
        fit = "partial"
    elif any(v is False for v in verdicts):
        fit = "none"
    else:
        fit = "unknown"

    # buyer role from the lead's own role words (job title, role, name, mailbox name, a stated "I am the ...")
    roles = [_norm(r) for r in (decision_roles or DEFAULT_DECISION_ROLES) if _norm(r)]
    mailbox = str(d.get("email") or "").split("@", 1)[0]
    mailbox = mailbox if re.fullmatch(r"[a-z]+", mailbox.lower()) else ""  # "ceo@acme.com" yes, "dean.smith@" no (a name)
    name_tail = str(d.get("name") or "").partition(",")[2]  # "Riya Sharma, CEO": the part after the comma
    role_text = _blob([d.get("job_title"), d.get("role"), d.get("designation"), name_tail, mailbox,
                       *re.findall(r"\bi(?:'m| am)(?: the| a| an)? ([a-z][a-z\- ]{2,40})", str(d.get("message") or "").lower())])
    role = "unknown"
    for words, label in ((roles, "decision_maker"), (INFLUENCER_WORDS, "influencer"), (USER_WORDS, "user")):
        found = [w for w in words if _has(role_text, w)]
        if found:
            role = label
            rules.append(f"buyer_role:{label}<-{found[0]}")
            break
    if role == "unknown":
        rules.append("buyer_role:unknown<-no role word")

    budget = parse_budget(d.get("budget"))
    if budget is None or budget_threshold is None:
        budget_fit = "unknown"
    else:
        budget_fit = "fit" if budget >= budget_threshold else "below"
        rules.append(f"budget_fit:{budget_fit}<-{budget:g} vs {budget_threshold:g}")
    days = parse_timeline_days(d)
    if days is None or max_timeline_days is None:
        timeline_fit = "unknown"
    else:
        timeline_fit = "fit" if days <= max_timeline_days else "late"
        rules.append(f"timeline_fit:{timeline_fit}<-{days} vs {max_timeline_days:g} days")

    return {"business_model": model, "offering_type": offering, "icp_fit": fit, "icp_class": f"{model}/{offering}/{fit}",
            "buyer_role": role, "budget_fit": budget_fit, "timeline_fit": timeline_fit, "rules": rules}
