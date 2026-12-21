"""Cross-run de-duplication: a lead this room already worked on is not rewritten or re-scored by a later run.

    drop_known(rows, leads) -> (fresh, known)
      rows   existing Leads dataset rows;  leads  normalised lead dicts (email, phone, website, name, city, lead_id)
      fresh  leads that are really new, plus leads whose row is still `new` (they reuse that row's lead_id)
      known  how many leads matched a row that already moved on (open, contacted, won, do_not_contact, ...)

Identity keys are the same as aentazo.leads.normalize.dedupe_keys (email, domain + phone, name + city)."""

from __future__ import annotations

from typing import Any

from aentazo.leads.normalize import dedupe_keys, normalize_lead


def _keys(row: dict[str, Any]) -> list[str]:
    return dedupe_keys(normalize_lead({k: row.get(k) for k in ("name", "company", "email", "phone", "city", "website")}))


def drop_known(rows: list[dict[str, Any]], leads: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    index: dict[str, dict[str, Any]] = {}
    for r in rows or []:
        for k in _keys(r):
            index.setdefault(k, r)
    fresh: list[dict[str, Any]] = []
    known = 0
    for lead in leads:
        hit = next((index[k] for k in dedupe_keys(lead) if k in index), None)
        if hit is None:
            fresh.append(lead)
        elif str(hit.get("status") or "") == "new":
            fresh.append({**lead, "lead_id": hit.get("lead_id") or lead.get("lead_id")})
        else:
            known += 1
    return fresh, known
