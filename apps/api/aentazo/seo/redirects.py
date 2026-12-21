"""Redirect planning and checks for a migration or restructure (deterministic).

    plan_redirects(old_urls, new_urls)   old URL → best new URL by path similarity, with a confidence label; unmatched
                                         old URLs are listed (never silently sent to the home page: that is a soft 404)
    analyse(observed)                    chains, loops, wrong status codes and non-final targets from observed hops
    rules_for(platform, plan)            ready-to-paste rules for the site's platform

`observed` is {old_url: [{"url": requested_url, "status": response_status}, ...]}: one entry per response in order, the first is
the old URL itself (e.g. 301), the last is the final page (e.g. 200)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from aentazo.services.canonical import canonicalize
from aentazo.services.text import content_tokens

PERMANENT = {301, 308}
TEMPORARY = {302, 303, 307}


def _path(url: str) -> str:
    return urlsplit(url).path.rstrip("/") or "/"


def _tokens(url: str) -> set[str]:
    return set(content_tokens(re.sub(r"[-_/]+", " ", _path(url)))) or {_path(url)}


def similarity(a: str, b: str) -> float:
    if _path(a) == _path(b):
        return 1.0
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


def plan_redirects(old_urls: list[str], new_urls: list[str], *, min_score: float = 0.5) -> dict[str, Any]:
    """{map: [{from, to, status, confidence, score, note}], unmatched: [...], duplicates: [...]}"""
    rows, unmatched, used = [], [], {}
    new_unique = list(dict.fromkeys(new_urls))
    for old in dict.fromkeys(old_urls):
        scored = sorted(((similarity(old, n), n) for n in new_unique), key=lambda t: -t[0])
        score, best = scored[0] if scored else (0.0, "")
        if score < min_score:
            unmatched.append({"from": old, "reason": f"no new URL is similar enough (best {score:.0%}): pick the target by hand or return 410 if the content is gone"})
            continue
        runner = scored[1][0] if len(scored) > 1 else 0.0
        conf = "exact path" if score == 1.0 else ("high" if score >= 0.6 and score - runner >= 0.2 else "review")
        used.setdefault(best, []).append(old)
        rows.append({"from": old, "to": best, "status": 301, "confidence": conf, "score": round(score, 2),
                     "note": "" if conf != "review" else f"match is only {score:.0%} similar (next best {runner:.0%}): confirm the target is the same topic"})
    dup = [{"to": t, "from": f} for t, f in used.items() if len(f) > 1]
    return {"map": rows, "unmatched": unmatched, "many_to_one": dup,
            "rules": ["Use 301 (permanent) for moved pages", "Redirect to the single final URL, never to another redirect", "Redirect page-to-page, not everything to the home page",
                      "Update internal links, canonicals and sitemap entries to the new URLs", "Keep the redirects for at least a year"]}


def analyse(observed: dict[str, list[dict[str, Any]]]) -> list[dict[str, str]]:
    """Findings (check, severity, evidence) from observed redirect hops."""
    out = []
    for old, hops in observed.items():
        chain = [h for h in hops if h.get("url")]
        if not chain:
            continue
        keys = [canonicalize(h["url"]) for h in chain]
        if len(set(keys)) < len(keys):
            out.append({"check": "redirect_chain", "severity": "critical", "evidence": "redirect loop: " + " → ".join(h["url"] for h in chain)})
            continue
        redirects = [h for h in chain if int(h.get("status") or 0) in PERMANENT | TEMPORARY]
        if len(redirects) > 1:
            out.append({"check": "redirect_chain", "severity": "major", "evidence": f"{len(redirects)} redirects in a row: " + " → ".join(h["url"] for h in chain)})
        elif redirects and int(redirects[0]["status"]) in TEMPORARY:
            nxt = chain[chain.index(redirects[0]) + 1]["url"] if chain.index(redirects[0]) + 1 < len(chain) else "the target"
            out.append({"check": "redirected", "severity": "minor", "evidence": f"{old} uses a temporary {redirects[0]['status']} to {nxt}: use 301 if the move is permanent"})
        final = chain[-1]
        if int(final.get("status") or 200) >= 400:
            out.append({"check": "broken", "severity": "critical", "evidence": f"{old} ends at {final['url']} which returns HTTP {final['status']}"})
    return out


def rules_for(platform: str, plan: dict[str, Any]) -> str:
    rows = plan["map"]
    if platform == "nextjs":
        body = ",\n".join(f"    {{ source: '{_path(r['from'])}', destination: '{_path(r['to'])}', permanent: true }}" for r in rows)
        return f"// next.config.js\nasync redirects() {{\n  return [\n{body}\n  ];\n}}"
    if platform == "wordpress":
        return "Redirection plugin → Import CSV (source,target,code):\n" + "\n".join(f"{_path(r['from'])},{r['to']},301" for r in rows)
    if platform == "webflow":
        return "Site settings → Hosting → 301 Redirects (Old path → New path):\n" + "\n".join(f"{_path(r['from'])} → {_path(r['to'])}" for r in rows)
    if platform == "shopify":
        return "Online Store → Navigation → URL Redirects → Import (CSV 'Redirect from,Redirect to'):\n" + "\n".join(f"{_path(r['from'])},{_path(r['to'])}" for r in rows)
    return "# nginx\n" + "\n".join(f"rewrite ^{re.escape(_path(r['from']))}/?$ {r['to']} permanent;" for r in rows)
