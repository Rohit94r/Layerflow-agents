"""Datasets, their records (search / sort / upsert / import) and the assistant playground."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from aentazo.api.common import owned
from aentazo.core.audit import audit
from aentazo.core.db import utcnow
from aentazo.core.deps import Principal, current_principal, get_db, require
from aentazo.core.errors import ApiError, bad_request, not_found
from aentazo.models import Agent, Dataset, DatasetRecord, Tenant
from aentazo.platform.assistant import chat, resolve_dataset
from aentazo.platform.datasets import (
    coerce_record,
    query_records,
    record_counts,
    record_key,
    search_text,
    upsert_record,
    validate_fields,
)
from aentazo.platform.plans import check_records
from aentazo.platform.schemas import (
    ChatRequest,
    DatasetPatch,
    DatasetWrite,
    ImportIn,
    RecordPatch,
    RecordWrite,
)
from aentazo.platform.serializers import dataset_out, iso, record_out
from aentazo.services.slug import slugify

router = APIRouter(tags=["datasets"])


def _fields(fields, key_field: str) -> list[dict]:
    try:
        return validate_fields([f.model_dump(exclude_none=True) for f in fields], key_field)
    except ValueError as exc:
        raise ApiError(422, "invalid_fields", str(exc)) from exc


async def _slug_free(db: AsyncSession, tenant_id: uuid.UUID, slug: str, exclude: uuid.UUID | None = None) -> None:
    row = (await db.execute(select(Dataset.id).where(Dataset.tenant_id == tenant_id, Dataset.slug == slug))).scalar_one_or_none()
    if row is not None and row != exclude:
        raise ApiError(409, "slug_taken", f"A dataset with slug '{slug}' already exists")


def _refs(value, ds_id: str) -> bool:
    if isinstance(value, str):
        return value == ds_id
    if isinstance(value, list):
        return any(_refs(v, ds_id) for v in value)
    if isinstance(value, dict):
        return any(_refs(v, ds_id) for v in value.values())
    return False


async def dataset_rooms(db: AsyncSession, tenant_id: uuid.UUID, rows: list[Dataset]) -> dict[uuid.UUID, dict]:
    """Per dataset: the room it belongs to (the team that declares it, else the team of the agent that fills it), the
    agents that read or write it, when a record last changed and the websites its records came from."""
    from sqlalchemy import func

    from aentazo.harness.registry import get_registry

    reg = get_registry()
    by_slug = {d["slug"]: t for t in reg.teams.values() for d in t.datasets}
    agents = list((await db.execute(select(Agent).where(Agent.tenant_id == tenant_id))).scalars())
    ids = [d.id for d in rows]
    last = dict((await db.execute(select(DatasetRecord.dataset_id, func.max(DatasetRecord.updated_at))
                                  .where(DatasetRecord.dataset_id.in_(ids)).group_by(DatasetRecord.dataset_id))).all()) if ids else {}
    hosts: dict[uuid.UUID, dict[str, int]] = {}
    if ids:
        for did, url, n in (await db.execute(select(DatasetRecord.dataset_id, DatasetRecord.source_url, func.count())
                                             .where(DatasetRecord.dataset_id.in_(ids), DatasetRecord.source_url.is_not(None))
                                             .group_by(DatasetRecord.dataset_id, DatasetRecord.source_url))).all():
            from urllib.parse import urlsplit

            h = (urlsplit(str(url)).hostname or "").removeprefix("www.")
            if h:
                hosts.setdefault(did, {})[h] = hosts.setdefault(did, {}).get(h, 0) + int(n)
    out: dict[uuid.UUID, dict] = {}
    for d in rows:
        writers = [a for a in agents if _refs(a.config or {}, str(d.id))]
        team = by_slug.get(d.slug)
        if team is None:
            for a in writers:
                m = reg.get(a.kind)
                if m is not None and m.team in reg.teams:
                    team = reg.teams[m.team]
                    break
        top = sorted((hosts.get(d.id) or {}).items(), key=lambda kv: -kv[1])
        out[d.id] = {"room": ({"key": team.key, "name": team.name, "color": team.color, "icon": team.icon} if team else None),
                     "agents": [{"id": str(a.id), "name": a.name, "kind": a.kind} for a in writers],
                     "last_record_at": iso(last.get(d.id)),
                     "sources": [{"host": h, "records": n} for h, n in top[:5]], "source_count": len(top)}
    return out


@router.get("/datasets")
async def list_datasets(principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    rows = list((await db.execute(select(Dataset).where(Dataset.tenant_id == principal.tenant_id).order_by(Dataset.created_at))).scalars())
    counts = await record_counts(db, [d.id for d in rows])
    meta = await dataset_rooms(db, principal.tenant_id, rows)
    return {"items": [{**dataset_out(d, counts.get(d.id, 0)), **meta.get(d.id, {})} for d in rows]}


@router.post("/datasets")
async def create_dataset(body: DatasetWrite, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    slug = body.slug or slugify(body.name, max_words=5).replace("article", "dataset")
    await _slug_free(db, principal.tenant_id, slug)
    ds = Dataset(tenant_id=principal.tenant_id, name=body.name, slug=slug, description=body.description or "",
                 key_field=body.key_field, fields=_fields(body.fields, body.key_field), public=bool(body.public))
    db.add(ds)
    await db.flush()
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="dataset.created", entity="dataset",
          entity_id=ds.id, detail={"message": f"Dataset {ds.name} created"})
    await db.commit()
    return dataset_out(ds, 0)


@router.get("/datasets/{dataset_id}")
async def get_dataset(dataset_id: str, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    ds = await owned(db, Dataset, dataset_id, principal.tenant_id, "dataset")
    return dataset_out(ds, (await record_counts(db, [ds.id])).get(ds.id, 0))


@router.patch("/datasets/{dataset_id}")
async def patch_dataset(dataset_id: str, body: DatasetPatch, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    ds = await owned(db, Dataset, dataset_id, principal.tenant_id, "dataset")
    key_field = body.key_field or ds.key_field
    if body.key_field and body.key_field != ds.key_field:
        n = (await record_counts(db, [ds.id])).get(ds.id, 0)
        if n:
            raise ApiError(409, "key_field_locked", "The key field cannot change while the dataset has records")
    if body.fields is not None:
        ds.fields = _fields(body.fields, key_field)
    elif body.key_field and body.key_field not in {f["key"] for f in ds.fields or []}:
        raise ApiError(422, "invalid_fields", f"key_field '{body.key_field}' must be one of the fields")
    ds.key_field = key_field
    if body.slug and body.slug != ds.slug:
        await _slug_free(db, principal.tenant_id, body.slug, ds.id)
        ds.slug = body.slug
    for k in ("name", "description", "public"):
        v = getattr(body, k)
        if v is not None:
            setattr(ds, k, v)
    ds.updated_at = utcnow()
    await db.commit()
    return dataset_out(ds, (await record_counts(db, [ds.id])).get(ds.id, 0))


@router.delete("/datasets/{dataset_id}", status_code=204)
async def delete_dataset(dataset_id: str, principal: Principal = Depends(require("agents.manage")), db: AsyncSession = Depends(get_db)):
    ds = await owned(db, Dataset, dataset_id, principal.tenant_id, "dataset")
    users = [a.name for a in (await db.execute(select(Agent).where(Agent.tenant_id == principal.tenant_id))).scalars()
             if (a.config or {}).get("dataset") == str(ds.id)]
    if users:
        raise ApiError(409, "dataset_in_use", f"Used by agent(s): {', '.join(users)}", {"agents": users})
    await db.delete(ds)
    await db.commit()
    return Response(status_code=204)


@router.get("/datasets/{dataset_id}/records")
async def list_records(
    dataset_id: str,
    q: str | None = None,
    sort: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_db),
):
    ds = await owned(db, Dataset, dataset_id, principal.tenant_id, "dataset")
    rows, total = await query_records(db, ds, q=q, sort=sort, limit=limit, offset=offset)
    return {"items": [record_out(r) for r in rows], "total": total}


@router.post("/datasets/{dataset_id}/records")
async def upsert(dataset_id: str, body: RecordWrite, principal: Principal = Depends(require("data.edit")), db: AsyncSession = Depends(get_db)):
    ds = await owned(db, Dataset, dataset_id, principal.tenant_id, "dataset")
    key = record_key(ds, coerce_record(ds, body.data))
    if key is not None and (await db.execute(select(DatasetRecord.id).where(DatasetRecord.dataset_id == ds.id, DatasetRecord.key == key))).scalar_one_or_none() is None:
        await check_records(db, await db.get(Tenant, principal.tenant_id))
    try:
        outcome, row = await upsert_record(db, ds, body.data, source_url=body.source_url, replace=True)
    except ValueError as exc:
        raise ApiError(422, "missing_key", str(exc)) from exc
    await db.commit()
    await db.refresh(row)
    return record_out(row)


@router.patch("/datasets/{dataset_id}/records/{record_id}")
async def patch_record(dataset_id: str, record_id: str, body: RecordPatch, principal: Principal = Depends(require("data.edit")), db: AsyncSession = Depends(get_db)):
    ds = await owned(db, Dataset, dataset_id, principal.tenant_id, "dataset")
    row = await owned(db, DatasetRecord, record_id, principal.tenant_id, "record")
    if row.dataset_id != ds.id:
        raise not_found("record")
    if body.data is not None:
        merged = coerce_record(ds, {**(row.data or {}), **body.data})
        key = record_key(ds, merged)
        if key is None:
            raise ApiError(422, "missing_key", f"Record has no value for the key field '{ds.key_field}'")
        row.key, row.data, row.search_text = key, merged, search_text(key, merged)
    if body.source_url is not None:
        row.source_url = body.source_url or None
    row.updated_at = ds.updated_at = utcnow()
    try:
        await db.commit()
    except IntegrityError as exc:
        raise ApiError(409, "duplicate_key", "Another record already has that key") from exc
    await db.refresh(row)
    return record_out(row)


@router.delete("/datasets/{dataset_id}/records/{record_id}", status_code=204)
async def delete_record(dataset_id: str, record_id: str, principal: Principal = Depends(require("data.edit")), db: AsyncSession = Depends(get_db)):
    ds = await owned(db, Dataset, dataset_id, principal.tenant_id, "dataset")
    row = await owned(db, DatasetRecord, record_id, principal.tenant_id, "record")
    if row.dataset_id != ds.id:
        raise not_found("record")
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


@router.post("/datasets/{dataset_id}/import")
async def import_rows(dataset_id: str, body: ImportIn, principal: Principal = Depends(require("data.edit")), db: AsyncSession = Depends(get_db)):
    ds = await owned(db, Dataset, dataset_id, principal.tenant_id, "dataset")
    tenant = await db.get(Tenant, principal.tenant_id)
    existing = set((await db.execute(select(DatasetRecord.key).where(DatasetRecord.dataset_id == ds.id))).scalars())
    new_keys = {k for k in (record_key(ds, coerce_record(ds, r)) for r in body.rows) if k and k not in existing}
    await check_records(db, tenant, adding=len(new_keys))
    counts = {"created": 0, "updated": 0, "skipped": 0}
    for row in body.rows:
        source = row.pop("source_url", None) if isinstance(row.get("source_url"), str) else None
        try:
            outcome, _ = await upsert_record(db, ds, row, source_url=source)
        except ValueError:
            counts["skipped"] += 1
            continue
        counts[outcome] += 1
    audit(db, tenant_id=principal.tenant_id, actor_type="user", actor_id=principal.user.id, action="dataset.imported", entity="dataset",
          entity_id=ds.id, detail={"message": f"Imported into {ds.name}: {counts['created']} new, {counts['updated']} updated, {counts['skipped']} skipped"})
    await db.commit()
    return counts


# ---------------------------------------------------------------- export / file import
def _cell(v):
    import json as _json

    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return ", ".join(_cell(x) for x in v)
    if isinstance(v, dict):
        return _json.dumps(v, ensure_ascii=False)
    return v


@router.get("/datasets/{dataset_id}/export")
async def export_dataset(dataset_id: str, format: str = Query("csv", pattern="^(csv|xlsx|json)$"),
                         principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    """Every record of the dataset as CSV, Excel or JSON. Columns follow the dataset's fields, then the source page and
    when the record was last updated. The file imports back unchanged (same key field)."""
    import csv
    import io
    import json as _json

    ds = await owned(db, Dataset, dataset_id, principal.tenant_id, "dataset")
    records = list((await db.execute(select(DatasetRecord).where(DatasetRecord.dataset_id == ds.id).order_by(DatasetRecord.key))).scalars())
    keys = [f["key"] for f in ds.fields or []]
    extra = sorted({k for r in records for k in (r.data or {}) if k not in keys})
    cols = keys + extra
    name = f"{ds.slug}-{utcnow().strftime('%Y%m%d-%H%M')}"
    if format == "json":
        body = _json.dumps({"dataset": ds.slug, "name": ds.name, "key_field": ds.key_field, "exported_at": utcnow().isoformat(),
                            "rows": [{**(r.data or {}), "source_url": r.source_url, "updated_at": iso(r.updated_at)} for r in records]},
                           ensure_ascii=False, indent=2)
        return Response(body, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    header = cols + ["source_url", "updated_at"]
    rows = [[_cell((r.data or {}).get(c)) for c in cols] + [r.source_url or "", iso(r.updated_at) or ""] for r in records]
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(header)
        w.writerows(rows)
        return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = (ds.name or ds.slug)[:31]
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0F766E")
    for r in rows:
        ws.append([(v[:32000] if isinstance(v, str) else v) for v in r])
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return Response(out.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})


def rows_from_xlsx(data: bytes) -> list[dict]:
    """First sheet, first row = column names. Empty rows are skipped."""
    import io

    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    head = next(it, None)
    if not head:
        return []
    names = [str(h).strip() if h is not None else "" for h in head]
    out = []
    for row in it:
        rec = {n: (v.isoformat() if hasattr(v, "isoformat") else v) for n, v in zip(names, row, strict=False) if n and v not in (None, "")}
        if rec:
            out.append(rec)
    return out


@router.post("/datasets/{dataset_id}/import-file")
async def import_file(dataset_id: str, body: dict, principal: Principal = Depends(require("data.edit")), db: AsyncSession = Depends(get_db)):
    """Import an Excel (.xlsx) file: {filename, content_base64}. Rows update records with the same key, new keys are
    added; `updated_at` from an earlier export is ignored. CSV and JSON are parsed in the browser and use /import."""
    import base64
    import binascii

    try:
        data = base64.b64decode(str(body.get("content_base64") or ""), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ApiError(422, "invalid_file", "The file could not be read") from exc
    if len(data) > 10 * 1024 * 1024:
        raise ApiError(413, "file_too_large", "Files up to 10 MB can be imported")
    try:
        rows = rows_from_xlsx(data)
    except Exception as exc:  # noqa: BLE001 - any parser error is the file's problem
        raise ApiError(422, "invalid_file", f"Not a readable Excel file: {str(exc)[:120]}") from exc
    if len(rows) > 5000:
        raise ApiError(422, "too_many_rows", "Import up to 5,000 rows at a time")
    for r in rows:
        r.pop("updated_at", None)
        if r.get("source_url") in ("", None):
            r.pop("source_url", None)
    return await import_rows(dataset_id, ImportIn(rows=rows), principal, db)


# ---------------------------------------------------------------- assistant
async def answer_chat(db: AsyncSession, tenant: Tenant, body: ChatRequest) -> dict:
    """Shared by the dashboard playground and the public /chat endpoint."""
    config: dict = {}
    model, name = "fast", "Comparison Assistant"
    ds = None
    if body.assistant_id:
        try:
            agent = await db.get(Agent, uuid.UUID(body.assistant_id))
        except ValueError:
            agent = None
        if agent is None or agent.tenant_id != tenant.id or agent.kind != "comparison_assistant":
            raise not_found("assistant")
        if not agent.enabled:
            raise ApiError(409, "assistant_disabled", "This assistant is disabled")
        config, model, name = dict(agent.config or {}), agent.model, agent.name
        ds = await resolve_dataset(db, tenant.id, config.get("dataset", ""))
    elif body.dataset:
        ds = await resolve_dataset(db, tenant.id, body.dataset)
    else:
        raise bad_request("dataset_required", "Pass assistant_id or dataset")
    if ds is None:
        raise not_found("dataset")
    return await chat(
        db, tenant, ds, message=body.message, history=[h.model_dump() for h in body.history or []],
        compare_keys=body.compare_keys, config=config, model=model, agent_name=name,
    )


@router.post("/assistant/chat")
async def assistant_chat(body: ChatRequest, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, principal.tenant_id)
    return await answer_chat(db, tenant, body)
