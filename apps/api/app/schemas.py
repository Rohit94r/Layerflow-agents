"""Request bodies. Responses are plain dicts built in app/serializers.py (one place that defines the wire shape)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator, model_validator

Category = Literal["brief", "thinking", "room", "playbook", "decisions", "deep_dive"]
Region = Literal["global", "us", "eu", "uk", "india", "mena", "apac", "africa", "latam"]
SourceKind = Literal["rss", "gdelt", "edgar", "ir", "hn", "reddit", "manual"]
Stage = Literal["research", "write", "edit", "seo", "qa"]
PublishTarget = Literal["export", "ten_static", "wordpress", "webhook"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginIn(Body):
    email: EmailStr
    password: str = Field(min_length=1, max_length=512)
    tenant_slug: str | None = Field(default=None, min_length=1, max_length=64)


class SetupIn(Body):
    """First-run owner account. Only accepted while the instance has no users."""

    email: EmailStr
    password: str = Field(min_length=10, max_length=512)
    name: str | None = Field(default=None, min_length=2, max_length=200)


class WorkspaceSwitchIn(Body):
    tenant_id: str


class InvitationAcceptIn(Body):
    token: str = Field(min_length=32, max_length=256)
    email: EmailStr
    password: str = Field(min_length=10, max_length=512)
    name: str | None = Field(default=None, min_length=2, max_length=200)


class InvitationCreateIn(Body):
    email: EmailStr
    role: Literal["admin", "editor", "reviewer", "viewer"] = "editor"


class TenantCreateIn(Body):
    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=2, max_length=200)
    domain: str | None = Field(default=None, max_length=253)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)


class TenantStatusIn(Body):
    status: Literal["active", "suspended"]


class TenantLimitsIn(Body):
    plan: str = Field(default="custom", min_length=1, max_length=48)
    max_active_users: int | None = Field(default=None, ge=1, le=10000)
    max_monthly_workflow_runs: int | None = Field(default=None, ge=1, le=10_000_000)
    max_concurrent_workflows: int | None = Field(default=None, ge=1, le=10000)
    max_scheduled_automations: int | None = Field(default=None, ge=1, le=100000)
    max_monthly_model_tokens: int | None = Field(default=None, ge=1, le=10_000_000_000)
    max_knowledge_bytes: int | None = Field(default=None, ge=1, le=10**13)


class TenantDeletionConfirmIn(Body):
    confirm_slug: str = Field(min_length=2, max_length=64)


class RetentionIn(Body):
    audit_days: int = Field(default=365, ge=7, le=3650)
    job_days: int = Field(default=30, ge=1, le=3650)
    model_run_output_days: int = Field(default=90, ge=1, le=3650)
    feed_item_days: int = Field(default=60, ge=1, le=3650)
    webhook_delivery_days: int = Field(default=30, ge=1, le=3650)


class SupportAccessIn(Body):
    reason: str = Field(min_length=10, max_length=500)
    duration_minutes: int = Field(default=60, ge=5, le=480)


class ModelPolicyIn(Body):
    allowed_models: list[str] = Field(default_factory=list, max_length=100)
    denied_models: list[str] = Field(default_factory=list, max_length=100)
    allowed_providers: list[str] = Field(default_factory=list, max_length=20)
    default_model: str | None = Field(default=None, max_length=200)
    max_tokens_per_run: int | None = Field(default=None, ge=1, le=200_000)

    @field_validator("allowed_models", "denied_models", "allowed_providers")
    @classmethod
    def _clean(cls, values: list[str]) -> list[str]:
        return sorted({value.strip() for value in values if value.strip()})


class OnboardingIn(Body):
    completed: dict[str, bool] | None = None
    dismissed: bool | None = None


WebhookEvent = Literal["workflow.completed", "workflow.failed", "workflow.approval_requested"]


class WebhookSubscriptionIn(Body):
    name: str = Field(min_length=2, max_length=120)
    url: HttpUrl
    events: list[WebhookEvent] = Field(min_length=1, max_length=3)


class WorkflowCreateIn(Body):
    slug: str = Field(min_length=2, max_length=96, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    graph: dict[str, Any]
    allowed_scopes: list[str] = Field(default_factory=lambda: ["workflow.data.read"], max_length=32)


class WorkflowRunIn(Body):
    input: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class WorkflowValidateIn(Body):
    graph: dict[str, Any]
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)


class AutomationCreateIn(Body):
    tenant_workflow_id: str
    name: str = Field(min_length=2, max_length=160)
    trigger_type: Literal["interval", "daily", "weekly", "webhook", "poll", "record_change", "workflow_completed"] = "interval"
    interval_minutes: int = Field(default=60, ge=5, le=10080)
    run_at_local: str = Field(default="09:00", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4], min_length=1, max_length=7)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    inputs: dict[str, Any] = Field(default_factory=dict)
    max_runs_per_day: int = Field(default=24, ge=1, le=1000)
    concurrency_limit: int = Field(default=1, ge=1, le=32)
    record_type: str | None = Field(default=None, min_length=1, max_length=64)
    record_actions: list[Literal["created", "updated", "deleted"]] = Field(default_factory=lambda: ["created", "updated"], max_length=3)
    source_workflow_id: str | None = Field(default=None, max_length=64)
    allow_self_trigger: bool = False
    failure_notify: bool = False

    @model_validator(mode="after")
    def require_trigger_config(self):
        if self.trigger_type == "record_change" and not self.record_type:
            raise ValueError("record_change automations require record_type")
        return self


class ApprovalDecisionIn(Body):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=1000)


class AgentInstanceIn(Body):
    version: str | None = Field(default=None, max_length=32)
    config: dict[str, Any] = Field(default_factory=dict)


ApiKeyScope = Literal["api.read", "workflow.run", "workflow.approve"]


class ApiKeyCreateIn(Body):
    name: str = Field(min_length=2, max_length=120)
    scopes: list[ApiKeyScope] = Field(min_length=1, max_length=3)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class KnowledgeDocumentIn(Body):
    title: str = Field(min_length=2, max_length=240)
    text: str | None = Field(default=None, max_length=200_000)
    source_url: HttpUrl | None = None

    @model_validator(mode="after")
    def require_one_source(self):
        if bool(self.text) == bool(self.source_url):
            raise ValueError("Provide exactly one of text or source_url")
        return self


class KnowledgeSearchIn(Body):
    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=10)


# ---- discovery ----
class FeedRefreshIn(Body):
    source_id: str | None = None


class PromoteIn(Body):
    category: Category | None = None
    angle: str | None = Field(default=None, max_length=500)
    auto: bool = True


class BulkPromoteIn(Body):
    ids: list[str] = Field(min_length=1, max_length=50)
    auto: bool = True


class IgnoreIn(Body):
    reason: str = Field(default="Not relevant", max_length=500)


class SourceIn(Body):
    kind: SourceKind
    name: str = Field(min_length=2, max_length=200)
    url: HttpUrl
    weight: float = Field(default=1.0, ge=0.1, le=2.0)
    region: Region | None = None
    group: str | None = Field(default=None, max_length=32)
    tier: str | None = Field(default=None, max_length=16)
    active: bool = True


class SourcePatch(Body):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    url: HttpUrl | None = None
    kind: SourceKind | None = None
    weight: float | None = Field(default=None, ge=0.1, le=2.0)
    region: Region | None = None
    group: str | None = Field(default=None, max_length=32)
    tier: str | None = Field(default=None, max_length=16)
    active: bool | None = None


# ---- topics & articles ----
class TopicIn(Body):
    title: str = Field(min_length=8, max_length=300)
    category: Category
    angle: str | None = Field(default=None, max_length=500)
    region: Region | None = None
    notes: str | None = Field(default=None, max_length=20000)
    links: list[HttpUrl] = Field(default_factory=list, max_length=10)
    auto: bool = True


class RunStageIn(Body):
    stage: Literal["research", "write", "edit", "seo", "qa", "auto"]


class ReviseIn(Body):
    stage: Literal["write", "edit", "seo"]
    instruction: str = Field(min_length=3, max_length=2000)


class SectionIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str
    heading: str = Field(max_length=160)
    paragraphs: list[str] = Field(default_factory=list)
    bullets: list[str] = Field(default_factory=list)
    pull_quote: str | None = None
    facts_used: list[int] = Field(default_factory=list)


class ArticlePatch(Body):
    title: str | None = Field(default=None, min_length=10, max_length=120)
    dek: str | None = Field(default=None, max_length=300)
    sections: list[SectionIn] | None = None
    takeaway: str | None = Field(default=None, max_length=600)
    note: str | None = Field(default=None, max_length=300)


class ReviewIn(Body):
    note: str | None = Field(default=None, max_length=2000)


class RejectIn(Body):
    reason: str = Field(min_length=3, max_length=2000)


class RequestRevisionIn(Body):
    reason: str = Field(min_length=3, max_length=2000)
    stage: Literal["write", "edit"] = "write"


class ForceReviewIn(Body):
    reason: str = Field(min_length=10, max_length=2000)


# ---- seo ----
class SeoPatch(Body):
    title_tag: str | None = Field(default=None, max_length=90)
    meta_description: str | None = Field(default=None, max_length=200)
    slug: str | None = Field(default=None, max_length=80)
    primary_keyword: str | None = Field(default=None, max_length=80)
    secondary_keywords: list[str] | None = None
    canonical_url: str | None = Field(default=None, max_length=300)
    h1: str | None = Field(default=None, max_length=120)


# ---- publications ----
class PublicationIn(Body):
    article_id: str
    target: PublishTarget | None = None
    scheduled_at: datetime | None = None  # null = next cadence slot


class DryRunIn(Body):
    article_id: str
    target: PublishTarget | None = None


class PublicationPatch(Body):
    scheduled_at: datetime | None = None
    status: Literal["cancelled"] | None = None


# ---- social ----
class SocialPatch(Body):
    text: str | None = Field(default=None, min_length=20, max_length=3000)
    hashtags: list[str] | None = Field(default=None, max_length=3)
    image_url: str | None = Field(default=None, max_length=500)
    status: Literal["draft_ready", "approved"] | None = None

    @field_validator("hashtags")
    @classmethod
    def _tags(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        out = []
        for tag in v:
            tag = tag.strip().lstrip("#")
            if not tag or not tag.replace("_", "").isalnum():
                raise ValueError(f"Invalid hashtag '{tag}'")
            out.append(tag)
        return out


# ---- settings ----
class TenantPatch(Body):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    domain: str | None = Field(default=None, max_length=200)
    timezone: str | None = Field(default=None, max_length=64)
    settings: dict[str, Any] | None = None


class PromptPut(Body):
    body: str = Field(min_length=20, max_length=60000)
    note: str | None = Field(default=None, max_length=300)


class PromptActivate(Body):
    version_id: str


class PersonaPut(Body):
    persona: str | None = Field(default=None, min_length=20, max_length=60000)
    banned_phrases: list[str] | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=300)


class AgentModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str | None = Field(default=None, max_length=200)
    temperature: float | None = Field(default=None, ge=0, le=1.5)
    num_ctx: int | None = Field(default=None, ge=1024, le=131072)
    max_tokens: int | None = Field(default=None, ge=32, le=16384)


class ModelsIn(Body):
    agents: dict[str, AgentModelConfig] = Field(default_factory=dict)


class ModelTestIn(Body):
    model: str | None = None


class IntegrationsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_target: PublishTarget | None = None
    ten_static: dict[str, Any] | None = None
    wordpress: dict[str, Any] | None = None
    webhook: dict[str, Any] | None = None
    linkedin: dict[str, Any] | None = None


class IntegrationTestIn(Body):
    target: Literal["export", "ten_static", "wordpress", "webhook", "linkedin"]


class EvalRunIn(Body):
    suite: Literal["critic", "pipeline", "deterministic"] = "critic"
    case_ids: list[str] | None = None


class MaintenanceIn(Body):
    older_than_days: int | None = Field(default=None, ge=1, le=3650)
    confirm: str = Field(min_length=3, max_length=64)
