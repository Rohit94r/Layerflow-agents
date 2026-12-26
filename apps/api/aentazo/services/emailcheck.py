"""Deterministic e-mail address checks for the Lead Generation room (tool `email.verify`).

Order of checks: syntax, free-webmail list, role-account prefix, disposable-domain list, then a DNS MX lookup
(dnspython, short timeout, run in a thread).

Statuses
    invalid_syntax  the address cannot be valid
    no_mx           the domain does not exist or publishes no mail server (definitive)
    valid_mx        the domain publishes at least one mail server
    unknown         DNS failed or timed out; never reported as valid, never guessed

There is deliberately NO SMTP probing (RCPT TO). It is unreliable (catch-all servers, greylisting, tarpits answer
anything) and abusive (it looks like a harvesting attack and gets the sender's IP blocklisted). A MX record only says
the domain can receive mail, not that this mailbox exists; callers must treat `valid_mx` as "deliverable domain".

Tests never touch real DNS. `tests/conftest.py` installs `fake_resolver` through `set_resolver()`, which answers from
`TEST_MX`. Other tests register a domain like this:

    from aentazo.services import emailcheck
    emailcheck.TEST_MX["acme-leads.example"] = ["mx.acme-leads.example"]   # has mail
    emailcheck.TEST_MX["gone.example"] = []                                  # no MX
    # any domain not in TEST_MX is "unknown" (DNS unavailable)

A resolver hook is `fn(domain) -> list[str] | None`: hosts (empty list = no MX) or None for a lookup failure.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from typing import Any

try:  # one source of truth for free webmail providers when the leads library is present
    from aentazo.leads.normalize import PERSONAL_DOMAINS as _PERSONAL
except ImportError:  # pragma: no cover
    _PERSONAL = frozenset()

FREE_WEBMAIL = frozenset(_PERSONAL) | frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "hotmail.com", "outlook.com", "live.com", "msn.com",
    "rediffmail.com", "icloud.com", "me.com", "aol.com", "protonmail.com", "proton.me", "ymail.com", "gmx.com", "mail.com",
    "zoho.com", "yandex.com", "hotmail.co.uk", "yahoo.co.uk"})
ROLE_PREFIXES = frozenset({
    "info", "sales", "admin", "administrator", "contact", "hello", "hi", "support", "help", "office", "admissions", "admission",
    "enquiry", "enquiries", "inquiry", "inquiries", "enquire", "mail", "team", "marketing", "hr", "careers", "jobs", "billing",
    "accounts", "accounting", "finance", "service", "services", "noreply", "no-reply", "donotreply", "postmaster", "webmaster",
    "reception", "feedback", "press", "media", "customercare", "care", "orders", "booking", "bookings", "reservations"})
DISPOSABLE = frozenset({
    "mailinator.com", "guerrillamail.com", "guerrillamail.net", "10minutemail.com", "tempmail.com", "temp-mail.org", "throwaway.email",
    "yopmail.com", "sharklasers.com", "getnada.com", "trashmail.com", "maildrop.cc", "dispostable.com", "fakeinbox.com",
    "mintemail.com", "mohmal.com", "emailondeck.com", "tempinbox.com"})

_LOCAL_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*$")
_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_TLD_RE = re.compile(r"^(?:[a-z]{2,24}|xn--[a-z0-9-]{2,59})$")

Resolver = Callable[[str], "list[str] | None"]
TEST_MX: dict[str, list[str]] = {}  # test-only fake MX map, see the module docstring
_resolver: Resolver | None = None
DNS_TIMEOUT_S = 4.0


def set_resolver(fn: Resolver | None) -> None:
    global _resolver
    _resolver = fn


def fake_resolver(domain: str) -> list[str] | None:
    return TEST_MX.get(domain)


def check_syntax(email: str) -> tuple[bool, str, str]:
    """(ok, local, domain). The domain is lower-cased and IDNA (punycode) encoded."""
    value = (email or "").strip()
    if not value or len(value) > 254 or value.count("@") != 1 or any(c.isspace() for c in value):
        return False, "", ""
    local, domain = value.rsplit("@", 1)
    if not local or len(local) > 64 or not _LOCAL_RE.match(local):
        return False, "", ""
    try:
        domain = domain.strip().lower().rstrip(".").encode("idna").decode("ascii")
    except UnicodeError:
        return False, "", ""
    labels = domain.split(".")
    if len(labels) < 2 or len(domain) > 253 or not all(_LABEL_RE.match(x) for x in labels) or not _TLD_RE.match(labels[-1]):
        return False, "", ""
    return True, local, domain


def _dns_mx(domain: str) -> list[str] | None:
    """Real lookup. [] = definitely no mail server; None = could not find out."""
    import dns.exception
    import dns.resolver

    r = dns.resolver.Resolver()
    r.lifetime = DNS_TIMEOUT_S
    r.timeout = DNS_TIMEOUT_S
    try:
        answer = r.resolve(domain, "MX")
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except (dns.exception.DNSException, OSError):
        return None
    hosts = sorted(str(rd.exchange).rstrip(".").lower() for rd in answer)
    return [h for h in hosts if h]  # a null MX ("." = domain accepts no mail) leaves []


async def lookup_mx(domain: str) -> list[str] | None:
    fn = _resolver
    if fn is None:
        from aentazo.core.config import get_settings

        if get_settings().app_env.lower() == "test":  # never reach the real network from the test suite
            return None
        fn = _dns_mx
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, domain), timeout=DNS_TIMEOUT_S + 2)
    except Exception:  # timeout or resolver failure: the honest answer is "unknown"
        return None


async def verify_email(email: str) -> dict[str, Any]:
    ok, local, domain = check_syntax(email)
    out: dict[str, Any] = {"email": (email or "").strip().lower(), "syntax_ok": ok, "domain": domain or None, "has_mx": None, "mx": [],
                           "free_webmail": False, "role_account": False, "disposable": False, "status": "invalid_syntax"}
    if not ok:
        return out
    out["email"] = f"{local.lower()}@{domain}"
    out["free_webmail"] = domain in FREE_WEBMAIL
    out["disposable"] = domain in DISPOSABLE
    out["role_account"] = re.split(r"[+.]", local.lower())[0] in ROLE_PREFIXES or local.lower() in ROLE_PREFIXES
    hosts = await lookup_mx(domain)
    if hosts is None:
        out["status"] = "unknown"
    elif hosts:
        out.update(has_mx=True, mx=hosts[:5], status="valid_mx")
    else:
        out.update(has_mx=False, status="no_mx")
    return out
