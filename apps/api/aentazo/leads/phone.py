"""Phone normalisation to E.164 (+<country code><national number>), deterministic, no dependency, no network.

    normalize_phone("098765 43210", "IN")      -> "+919876543210"
    normalize_phone("020 2567 8900", "IN")     -> "+912025678900"
    normalize_phone("+44 20 7946 0958", "IN")  -> "+442079460958"   (already international: the default is ignored)
    normalize_phone("12345", "IN")             -> None              (implausible: never guessed)

Rules: an explicit "+" or "00" prefix means the number already carries its country code. Otherwise the number is
national and gets the default country's code (a single leading trunk "0" is dropped). A number that starts with the
default country's code and has the right total length is taken as international. Anything whose length does not fit
the country, or that is all one repeated digit, is invalid (None); nothing is invented."""

from __future__ import annotations

import re
from typing import Any

# country -> (calling code, min national digits, max national digits, trunk prefix dropped from national numbers)
COUNTRIES: dict[str, tuple[str, int, int, str]] = {
    "IN": ("91", 10, 10, "0"), "US": ("1", 10, 10, ""), "CA": ("1", 10, 10, ""), "GB": ("44", 9, 10, "0"),
    "AE": ("971", 8, 9, "0"), "AU": ("61", 9, 9, "0"), "NZ": ("64", 8, 10, "0"), "SG": ("65", 8, 8, ""), "DE": ("49", 6, 11, "0"),
    "FR": ("33", 9, 9, "0"), "ES": ("34", 9, 9, ""), "IT": ("39", 6, 11, ""), "NL": ("31", 9, 9, "0"), "IE": ("353", 7, 9, "0"),
    "ZA": ("27", 9, 9, "0"), "NG": ("234", 8, 10, "0"), "KE": ("254", 8, 9, "0"), "SA": ("966", 8, 9, "0"), "QA": ("974", 8, 8, ""),
    "BD": ("880", 9, 10, "0"), "PK": ("92", 9, 10, "0"), "LK": ("94", 9, 9, "0"), "NP": ("977", 8, 10, "0"), "MY": ("60", 8, 10, "0"),
    "ID": ("62", 8, 11, "0"), "PH": ("63", 9, 10, "0"), "BR": ("55", 10, 11, "0"), "MX": ("52", 10, 10, ""),
}
DEFAULT_COUNTRY = "IN"
_EXT_RE = re.compile(r"(?i)\s*(?:ext\.?|extn\.?|extension|x)\s*\d{1,6}\s*$")


def country_code(country: str | None) -> str:
    return COUNTRIES.get((country or DEFAULT_COUNTRY).strip().upper(), COUNTRIES[DEFAULT_COUNTRY])[0]


def _plausible(digits: str) -> bool:
    return 8 <= len(digits) <= 15 and len(set(digits)) > 1 and not digits.startswith("0")


def normalize_phone(value: Any, default_country: str | None = DEFAULT_COUNTRY) -> str | None:
    """E.164 string or None. Pure function: the same input always gives the same output."""
    if value is None:
        return None
    s = re.sub(r"\s+", " ", str(value)).strip()
    if s.lower().startswith("tel:"):
        s = s[4:]
    s = _EXT_RE.sub("", s.split(";", 1)[0]).strip()
    if not s:
        return None
    digits = re.sub(r"\D", "", s)
    if not digits:
        return None
    if s.startswith("+"):
        return f"+{digits}" if _plausible(digits) else None
    if digits.startswith("00"):
        digits = digits[2:]
        return f"+{digits}" if _plausible(digits) else None
    code, lo, hi, trunk = COUNTRIES.get((default_country or DEFAULT_COUNTRY).strip().upper(), COUNTRIES[DEFAULT_COUNTRY])
    # Country code typed without a "+" (919876543210): accept only when the remaining length fits the country exactly.
    if digits.startswith(code) and lo <= len(digits) - len(code) <= hi and len(digits) > hi:
        national = digits[len(code):]
        return f"+{code}{national}" if len(set(national)) > 1 else None
    national = digits[len(trunk):] if trunk and digits.startswith(trunk) else digits
    if not lo <= len(national) <= hi or len(set(national)) < 2:
        return None
    if code == "91" and len(national) == 10 and national[0] == "0":
        return None
    return f"+{code}{national}"
