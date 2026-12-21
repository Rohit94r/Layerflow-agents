"""Name casualising for outreach (deterministic, no model, never invents).

    first_name("Dr. RIYA SHARMA")            -> "Riya"
    first_name("Sharma, Riya")               -> "Riya"
    first_name(None, "riya.sharma@acme.com") -> "Riya"   (only for a clear first.last mailbox when no name is given)
    company_short("ACME SOLUTIONS PVT. LTD.") -> "ACME Solutions"
    company_short("The Bright Path Pvt Ltd")  -> "Bright Path"

A name that is empty, an email, a role mailbox ("info", "admissions") or only initials gives an empty first name:
a greeting is never guessed."""

from __future__ import annotations

import re
from typing import Any

TITLES = frozenset({"dr", "mr", "mrs", "ms", "miss", "mx", "prof", "professor", "shri", "smt", "sri", "sir", "madam", "er", "ca", "adv"})
SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "phd", "md", "mba"})
# Words that make a "name" a team or a mailbox, not a person.
GENERIC = frozenset({
    "info", "admin", "administrator", "admissions", "admission", "sales", "contact", "support", "team", "office", "hello", "hi", "enquiry",
    "enquiries", "inquiry", "inquiries", "mail", "help", "service", "services", "marketing", "hr", "careers", "accounts", "billing",
    "reception", "customer", "care", "noreply", "no", "reply", "webmaster", "press", "media", "general", "desk", "unknown", "anonymous",
    "test", "user", "lead", "guest", "staff",
})

NICKNAMES = {"william": "Will", "robert": "Rob", "richard": "Rich", "michael": "Mike", "christopher": "Chris", "jonathan": "Jon",
             "matthew": "Matt", "andrew": "Andy", "alexander": "Alex", "benjamin": "Ben", "daniel": "Dan", "joseph": "Joe",
             "thomas": "Tom", "nicholas": "Nick", "timothy": "Tim", "samuel": "Sam", "katherine": "Kate", "elizabeth": "Liz"}
# Generic trailing words dropped from a company name unless they are its only identifying word.
GENERIC_TAIL = frozenset({"group", "services", "solutions", "associates", "company", "realty", "real estate", "healthcare", "laboratory",
                          "family", "center", "centre", "clinic"})

_LEGAL_TAIL = re.compile(
    r"(?:[\s,&]+(?:limited\s+liability\s+(?:company|partnership)|pvt\.?\s*ltd\.?|private\s+limited|private\s+ltd\.?|pty\.?\s*ltd\.?|limited|ltd\.?|llc|l\.l\.c\.?|llp|l\.l\.p\.?|inc\.?|"
    r"incorporated|corp\.?|corporation|co\.?|company|gmbh|s\.a\.?|sa|ag|plc|lp|opc|bv|b\.v\.?|nv|sarl|s\.r\.l\.?|srl|pte\.?\s*ltd\.?))+[\s.,]*$",
    re.IGNORECASE)


def _clean(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _title_word(w: str, *, force: bool) -> str:
    """Title-case one word; mixed-case words (McDonald, D'Souza, DeSouza) are kept unless `force`."""
    letters = [c for c in w if c.isalpha()]
    if not letters:
        return w
    if not force and not (w.isupper() or w.islower()):
        return w
    out = []
    for part in re.split(r"(-)", w):
        if part == "-":
            out.append(part)
            continue
        sub = re.split(r"(['’])", part.lower())
        built = []
        for s in sub:
            built.append(s if s in ("'", "’") else s[:1].upper() + s[1:])
        p = "".join(built)
        # Mc / Mac prefixes: MCDONALD -> McDonald, macdonald stays Macdonald (Mac is ambiguous: Macy, Mack).
        m = re.match(r"^(Mc)([a-z]{3,})$", p)
        if m:
            p = "Mc" + m.group(2).capitalize()
        out.append(p)
    return "".join(out)


def _strip_titles(tokens: list[str]) -> list[str]:
    while tokens and tokens[0].lower().strip(".") in TITLES:
        tokens = tokens[1:]
    while tokens and tokens[-1].lower().strip(".,") in SUFFIXES:
        tokens = tokens[:-1]
    return tokens


def _is_initial(tok: str) -> bool:
    return len(tok.strip(".")) <= 1


def _valid_word(tok: str) -> bool:
    return bool(re.fullmatch(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*\.?", tok, re.UNICODE))


def _from_name(name: str) -> str:
    s = _clean(name)
    if not s or "@" in s or re.search(r"\d", s) or "://" in s:
        return ""
    if "," in s:
        last, _, rest = s.partition(",")
        rest_tokens = _strip_titles(rest.split())
        if rest_tokens and not all(t.lower().strip(".") in SUFFIXES for t in rest_tokens) and last.strip():
            tokens = rest_tokens
        else:
            tokens = _strip_titles(last.split())
    else:
        tokens = _strip_titles(s.split())
    if not tokens:
        return ""
    first = tokens[0]
    if _is_initial(first) or not _valid_word(first):
        return ""
    if any(t.lower().strip(".") in GENERIC for t in tokens):
        return ""
    allcaps = s.upper() == s and any(c.isalpha() for c in s)
    return _title_word(first.rstrip("."), force=allcaps)


def _from_email(email: str) -> str:
    local = _clean(email).lower().split("@", 1)[0]
    m = re.fullmatch(r"([a-z]{2,})[._-]([a-z]{2,})", local)
    if not m or m.group(1) in GENERIC or m.group(2) in GENERIC or m.group(1) in TITLES:
        return ""
    return m.group(1).capitalize()


def first_name(name: Any = None, email: Any = None, *, nicknames: bool = False) -> str:
    """First name for a greeting, or '' when it cannot be known without guessing."""
    got = _from_name(str(name or ""))
    if not got and not _clean(name) and email and "@" in str(email):  # a given name that is not a person's is never replaced by the mailbox
        got = _from_email(str(email))
    return NICKNAMES.get(got.lower(), got) if (got and nicknames) else got


def company_short(company: Any) -> str:
    """The name people use for the company: legal suffixes and a leading 'The' removed; ALL CAPS title-cased (acronyms kept:
    words of up to 3 letters or without vowels, e.g. IBM, KPMG). '' when nothing is left."""
    s = _clean(company)
    if not s:
        return ""
    prev = None
    while prev != s:
        prev = s
        s = _LEGAL_TAIL.sub("", " " + s).strip(" ,&-")
    s = re.sub(r"^the\s+", "", s, flags=re.IGNORECASE).strip(" ,&-")
    if not s:
        return ""
    while True:  # "Midtown Dental Group" -> "Midtown Dental"; a lone generic word stays
        low = s.lower()
        cut = next((g for g in ("real estate", *sorted(GENERIC_TAIL - {"real estate"})) if low.endswith(" " + g) and len(s) > len(g) + 1), None)
        if not cut:
            break
        s = s[: -len(cut)].strip(" ,&-")
    letters = [c for c in s if c.isalpha()]
    if letters and all(c.isupper() for c in letters):
        # IBM, KPMG, TCS stay; BRIGHT PATH -> Bright Path (an all-caps word with a vowel and 4+ letters is a word, not an acronym)
        words = [w if (w.isalpha() and (len(w) <= 3 or not set(w.lower()) & set("aeiouy"))) else _title_word(w, force=True)
                 for w in s.split()]
        s = " ".join(words)
    return s
