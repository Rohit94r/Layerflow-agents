"""CSS selector rules and published structured data for the Structured Extractor (pure functions).

A rule is {field, selector, attr?, many?}. The setting is a text box holding either a JSON array of rules or one rule
per line:  field | css selector | attribute (optional, empty = the text) | many (optional: "many", "*" or "list").
Values come from the page itself: nothing is guessed here."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

from cssselect import GenericTranslator, SelectorError

from aentazo.platform.datasets import coerce_value
from aentazo.platform.extract import select
from aentazo.platform.webparse import ALIASES, flatten, structured_entities
from aentazo.services.text import normalize_space
from aentazo.subagents.collect.ai_extract import field_spec

URL_ATTRS = ("href", "src", "data-src", "action", "poster")
MANY = {"many", "*", "list", "true", "yes", "all"}


def field_key(name: str) -> str:
    return field_spec(name)["key"]


def parse_rules(raw: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """(rules, problems). A bad rule is reported and skipped, never silently ignored."""
    problems: list[str] = []
    entries: list[Any] = []
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith(("[", "{")):
            try:
                data = json.loads(text)
            except ValueError as exc:
                return [], [f"The selector rules are not valid JSON: {exc}"]
            entries = data if isinstance(data, list) else [data]
        else:
            for line in text.splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    entries.append([p.strip() for p in line.split("|")])
    elif isinstance(raw, list):
        entries = raw
    elif isinstance(raw, dict):
        entries = [raw]
    rules: list[dict[str, Any]] = []
    for i, e in enumerate(entries, 1):
        if isinstance(e, list):
            e = {"field": e[0] if e else "", "selector": e[1] if len(e) > 1 else "", "attr": e[2] if len(e) > 2 else "",
                 "many": (e[3] if len(e) > 3 else "").lower() in MANY}
        if not isinstance(e, dict):
            problems.append(f"Rule {i} is not a rule")
            continue
        name = str(e.get("field") or e.get("key") or e.get("name") or "").strip()
        selector = str(e.get("selector") or "").strip()
        if not name or not selector:
            problems.append(f"Rule {i} needs a field name and a selector")
            continue
        try:
            GenericTranslator().css_to_xpath(selector)
        except (SelectorError, Exception) as exc:  # noqa: BLE001 - cssselect raises several error types
            problems.append(f"Rule '{name}': invalid CSS selector '{selector}' ({str(exc)[:80]})")
            continue
        attr = str(e.get("attr") or "").strip()
        rules.append({"field": field_key(name), "label": name, "selector": selector, "attr": "" if attr.lower() == "text" else attr,
                      "many": bool(e.get("many")) if not isinstance(e.get("many"), str) else e["many"].lower() in MANY})
    return rules, problems


def _value(el: Any, attr: str, base_url: str) -> str | None:
    if attr:
        v = el.get(attr)
        if v and attr in URL_ATTRS:
            v = urljoin(base_url, v.strip())
        return normalize_space(v) if v else None
    return normalize_space(el.text_content()) or None


def apply_rules(node: Any, rules: list[dict[str, Any]], base_url: str) -> dict[str, Any]:
    """{field: value | [values]} for the rules that matched inside `node`; a rule that matches nothing leaves its field out."""
    out: dict[str, Any] = {}
    for r in rules:
        els = select(node, r["selector"])
        values = [v for el in els if (v := _value(el, r["attr"], base_url))]
        if not values:
            continue
        ftype = field_spec(r["label"])["type"]
        if r["many"]:
            out[r["field"]] = values
        else:
            raw = values[0]
            coerced = coerce_value(ftype, raw) if ftype in ("number", "date") else raw
            out[r["field"]] = coerced if coerced is not None else raw
    return out


def structured_for(tree: Any, fields: list[str]) -> tuple[dict[str, Any], dict[str, str]]:
    """Values for `fields` published by the page itself: JSON-LD, microdata or Open Graph, matched by key, schema.org
    alias or camelCase. Returns (values, {field: source}). Nothing is invented: a field the page does not publish is absent."""
    ents, source = structured_entities(tree)
    if not ents or not source:
        return {}, {}
    values: dict[str, Any] = {}
    for ent in ents[:5]:
        flat = flatten(ent)
        low = {k.lower().replace("_", ""): v for k, v in flat.items()}
        for key in fields:
            if key in values:
                continue
            cands = [*ALIASES.get(key, ()), key, re.sub(r"_([a-z])", lambda m: m.group(1).upper(), key)]
            for c in cands:
                v = flat.get(c, low.get(c.lower().replace("_", "")))
                if v not in (None, "", []):
                    values[key] = v if not isinstance(v, dict) else json.dumps(v)[:300]
                    break
    return values, {k: source for k in values}
