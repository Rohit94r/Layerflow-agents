"""The CollegeApplier sample project: one workspace, SAMPLE-labelled colleges, SEO Room + Lead Room activated with
the sample settings; idempotent; no runs, content, leads or activity are invented."""

from __future__ import annotations

from sqlalchemy import func, select

from aentazo.sample.collegeapplier import load_spec, seed_collegeapplier
from aentazo.core.db import session_factory
from aentazo.models import Agent, ContentItem, Dataset, DatasetRecord, PipelineRun, Tenant


async def test_seed_sample_is_labelled_idempotent_and_invents_no_activity(tenant):
    spec = load_spec()
    first = await seed_collegeapplier()
    assert first["workspace"] == "collegeapplier" and first["created"] is True
    assert first["records_added"] == len(spec["datasets"][0]["records"])
    assert [t["team"] for t in first["teams"]] == ["seo", "leads"]
    assert first["ignored_settings"] == [], "every sample setting maps to a real agent setting"
    second = await seed_collegeapplier()
    assert second["created"] is False and second["records_added"] == 0

    async with session_factory()() as db:
        t = (await db.execute(select(Tenant).where(Tenant.slug == "collegeapplier"))).scalar_one()
        ds = (await db.execute(select(Dataset).where(Dataset.tenant_id == t.id, Dataset.slug == "colleges"))).scalar_one()
        assert "SAMPLE" in ds.name or "SAMPLE" in ds.description
        names = (await db.execute(select(DatasetRecord.key).where(DatasetRecord.dataset_id == ds.id))).scalars().all()
        assert names and all(n.lower().startswith("sample") for n in names)
        kinds = set((await db.execute(select(Agent.kind).where(Agent.tenant_id == t.id))).scalars())
        assert {"keyword_locale", "blog_writer", "lead_scorer", "lead_finder", "quality_fact_gate"} <= kinds
        kw = (await db.execute(select(Agent).where(Agent.tenant_id == t.id, Agent.kind == "keyword_locale"))).scalar_one()
        assert kw.config["local_dataset"] == str(ds.id) and "kolkata" in kw.config["cities"]
        for model in (PipelineRun, ContentItem):
            assert (await db.execute(select(func.count()).select_from(model).where(model.tenant_id == t.id))).scalar_one() == 0
