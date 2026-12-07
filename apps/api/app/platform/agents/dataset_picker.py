"""dataset_picker: take the next N records from a dataset whose status field has a given value (e.g. keywords marked
"new" in the SEO Room's keyword backlog), pass them on as items and mark them (e.g. "used") so tomorrow's run picks
different ones. Test runs only read. Input items are ignored."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from app.core.db import session_factory, utcnow
from app.models import Dataset, DatasetRecord
from app.platform.datasets import search_text
from app.platform.flow import FlowItem


async def run(ctx, cfg: dict[str, Any], items: list[FlowItem]) -> list[FlowItem]:
    field, wanted, mark = cfg.get("status_field") or "status", cfg.get("pick_value") or "new", cfg.get("mark_as") or "used"
    limit = int(cfg.get("count", 2))
    title_field = cfg.get("title_field") or ""
    try:
        ds_id = uuid.UUID(str(cfg.get("dataset")))
    except ValueError as exc:
        raise ValueError("Pick the dataset to take records from") from exc
    out: list[FlowItem] = []
    async with session_factory()() as db:
        ds = await db.get(Dataset, ds_id)
        if ds is None or ds.tenant_id != ctx.tenant.id:
            raise ValueError("That dataset does not exist in this workspace")
        rows = (await db.execute(select(DatasetRecord).where(DatasetRecord.dataset_id == ds.id).order_by(DatasetRecord.created_at))).scalars()
        for row in rows:
            data = dict(row.data or {})
            if str(data.get(field) or wanted) != wanted:  # records without a status count as "new"
                continue
            title = str(data.get(title_field) or data.get(ds.key_field) or row.key)
            out.append(FlowItem(title=title, text=title, url=row.source_url, data={**data, "record_key": row.key}))
            if ctx.persist and mark:
                data[field] = mark
                data[f"{field}_at"] = utcnow().isoformat()
                row.data, row.search_text = data, search_text(row.key, data)
            if len(out) >= limit:
                break
        if ctx.persist:
            await db.commit()
    await ctx.log(f"Picked {len(out)} record(s) from {ds.name}" + (f" and marked them '{mark}'" if ctx.persist and mark and out else ""))
    if not out:
        await ctx.log(f"Nothing left with {field} = '{wanted}': add more (e.g. run keyword research)", "warn")
    return out
