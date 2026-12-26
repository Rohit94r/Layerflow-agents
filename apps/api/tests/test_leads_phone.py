"""aentazo.leads.phone: deterministic E.164 normalisation with a default country."""

from __future__ import annotations

import pytest

from aentazo.leads.phone import normalize_phone


@pytest.mark.parametrize("value,country,expected", [
    ("+91 98765 43210", "IN", "+919876543210"),
    ("098765 43210", "IN", "+919876543210"),
    ("98765-43210", "IN", "+919876543210"),
    ("  9876543210 ", "IN", "+919876543210"),
    ("919876543210", "IN", "+919876543210"),
    ("020 2567 8900", "IN", "+912025678900"),
    ("tel:+91 20 5550 0199", "IN", "+912055500199"),
    ("+44 20 7946 0958", "IN", "+442079460958"),
    ("0044 20 7946 0958", "IN", "+442079460958"),
    ("(415) 555-2671", "US", "+14155552671"),
    ("1 415 555 2671 ext 12", "US", "+14155552671"),
    ("020 7946 0958", "GB", "+442079460958"),
    ("12345", "IN", None),
    ("0000000000", "IN", None),
    ("+1", "IN", None),
    ("call us", "IN", None),
    ("", "IN", None),
    (None, "IN", None),
])
def test_normalize_phone(value, country, expected):
    assert normalize_phone(value, country) == expected


def test_normalize_phone_is_deterministic_and_idempotent():
    values = ["+91 98765 43210", "020 2567 8900", "(415) 555-2671", "12345"]
    for v in values:
        first = normalize_phone(v, "IN")
        assert all(normalize_phone(v, "IN") == first for _ in range(5))
        if first:
            assert normalize_phone(first, "US") == first, "already international: the default country is ignored"
