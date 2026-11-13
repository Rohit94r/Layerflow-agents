"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, CardHeader, ErrorState, Field, Input, PageHeader, Select, Skeleton, StatusDot, Tabs, Textarea } from "@/components/ui";
import { get, post } from "@/lib/api";
import { ago, dateTime, ms, num } from "@/lib/format";
import { useAction } from "@/lib/hooks";

type TenantSummary = {
  tenant_id: string; slug: string; name: string; status: string; plan: string;
  usage: Record<string, number>; limits: Record<string, number>;
};
type Operations = { generated_at: string; queue: { queued: number; running: number; oldest_queued_at: string | null }; tenants: TenantSummary[] };
type DeletionRequest = { id: string; tenant_slug: string; requested_by_email: string; requested_at: string; status: string };
type ModelHealth = { ok: boolean; provider: string; base_url?: string; models: string[]; detail?: string };
type Health = {
  generated_at: string;
  queue: { queued: number; running: number; dead: number; oldest_queued_age_s: number | null };
  workers: { live: number; total: number; items: { worker_id: string; last_seen: string; info: Record<string, unknown> }[] };
  stuck_running_jobs: number;
  webhook_delivery_failures: number;
  model: ModelHealth;
};
type Metrics = {
  generated_at: string;
  jobs: { queued: number; running: number; done: number; dead: number; failed: number; completed_24h: number; failed_24h: number };
  queue_age_s: number | null;
  workflow_runs_24h: number;
  webhook_failures: number;
  ledger_month: Record<string, number>;
  model: ModelHealth;
};
type DeadLetter = { id: string; tenant_id: string; type: string; status: string; attempts: number; max_attempts: number; last_error: string | null; created_at: string; finished_at: string | null };
type DeliveryFailure = { id: string; tenant_id: string; subscription_id: string; event_type: string; attempts: number; last_error: string | null; response_status: number | null; created_at: string };
type AuditEvent = { id: number | string; tenant_id: string; actor_type: string; actor_id: string | null; action: string; entity: string; entity_id: string | null; detail: Record<string, unknown> | null; created_at: string };
type SupportGrant = { tenant_id: string; token: string; expires_at: string; scope: string; reason: string };
type SupportView = { tenant: { id: string; slug: string; name: string; status: string }; usage: { plan: string; usage: Record<string, number | Record<string, number>> }; scope: string; expires_at: string };

type Tab = "overview" | "health" | "metrics" | "dead-letter" | "webhooks" | "audit" | "support";

export default function PlatformOperationsPage() {
  const [tab, setTab] = useState<Tab>("overview");
  const [auditAction, setAuditAction] = useState("");
  const [auditFilter, setAuditFilter] = useState("");
  const [supportTenant, setSupportTenant] = useState("");
  const [supportReason, setSupportReason] = useState("");
  const [supportMinutes, setSupportMinutes] = useState(60);
  const [supportGrant, setSupportGrant] = useState<SupportGrant | null>(null);
  const [supportView, setSupportView] = useState<SupportView | null>(null);

  const operations = useQuery({ queryKey: ["platform-operations"], queryFn: () => get<Operations>("/platform/operations") });
  const deletions = useQuery({ queryKey: ["deletion-requests"], queryFn: () => get<{ items: DeletionRequest[] }>("/platform/deletion-requests") });
  const health = useQuery({ queryKey: ["platform-health"], queryFn: () => get<Health>("/platform/health"), enabled: tab === "health", refetchInterval: 15_000 });
  const metrics = useQuery({ queryKey: ["platform-metrics"], queryFn: () => get<Metrics>("/platform/metrics"), enabled: tab === "metrics" });
  const deadLetters = useQuery({ queryKey: ["platform-dead-letter"], queryFn: () => get<{ items: DeadLetter[] }>("/platform/jobs/dead-letter"), enabled: tab === "dead-letter" });
  const failures = useQuery({ queryKey: ["platform-webhook-failures"], queryFn: () => get<{ items: DeliveryFailure[] }>("/platform/webhook-deliveries/failures"), enabled: tab === "webhooks" });
  const audit = useQuery({ queryKey: ["platform-audit", auditFilter], queryFn: () => get<{ items: AuditEvent[] }>("/platform/audit", { action: auditFilter || undefined }), enabled: tab === "audit" });

  const purge = useAction(({ id, slug }: { id: string; slug: string }) => post(`/platform/deletion-requests/${id}/purge`, { confirm_slug: slug }), { success: "Workspace data purged", invalidate: [["platform-operations"], ["deletion-requests"]] });
  const retryJob = useAction((id: string) => post(`/platform/jobs/${id}/retry`), { success: "Job requeued", invalidate: [["platform-dead-letter"], ["platform-health"]] });
  const runRetention = useAction((tenantId: string) => post(`/platform/tenants/${tenantId}/retention/run`), { success: "Retention applied", invalidate: [["platform-operations"]] });
  const grantSupport = useAction(() => post<SupportGrant>(`/platform/tenants/${supportTenant}/support-access`, { reason: supportReason, duration_minutes: supportMinutes }), {
    success: "Read-only support access granted",
    onSuccess: (grant) => { setSupportGrant(grant); setSupportView(null); },
  });
  const readSupport = useAction((token: string) => get<SupportView>(`/platform/support-access/${token}`), {
    success: "Support access record read",
    onSuccess: (view) => setSupportView(view),
  });

  const tenantName = (tenantId: string) => operations.data?.tenants.find((tenant) => tenant.tenant_id === tenantId)?.slug ?? tenantId;

  return <div className="space-y-4">
    <PageHeader title="Platform operations" subtitle="Restricted operator console for workspace status, reliability, delivery failures, audit search and read-only support access." />
    <Tabs
      value={tab}
      onChange={setTab}
      tabs={[
        { value: "overview", label: "Overview" },
        { value: "health", label: "Health" },
        { value: "metrics", label: "Metrics" },
        { value: "dead-letter", label: "Dead letters", count: deadLetters.data?.items.length },
        { value: "webhooks", label: "Webhook failures", count: failures.data?.items.length },
        { value: "audit", label: "Audit search" },
        { value: "support", label: "Support access" },
      ]}
    />

    {tab === "overview" ? operations.isPending ? <Skeleton className="h-48" /> : operations.isError ? <ErrorState error={operations.error} onRetry={() => operations.refetch()} /> : <>
      <Card><CardHeader title="Shared queue" subtitle={`Snapshot ${new Date(operations.data.generated_at).toLocaleString()}`} />
        <div className="grid gap-4 p-4 text-sm sm:grid-cols-3"><p>Queued: <b>{operations.data.queue.queued}</b></p><p>Running: <b>{operations.data.queue.running}</b></p><p>Oldest queued: <b>{operations.data.queue.oldest_queued_at ? new Date(operations.data.queue.oldest_queued_at).toLocaleString() : "None"}</b></p></div>
      </Card>
      <Card><CardHeader title="Workspaces" />
        <div className="divide-y divide-line">{operations.data.tenants.map((tenant) => <div key={tenant.tenant_id} className="flex flex-wrap items-center gap-3 px-4 py-3">
          <div className="min-w-48 flex-1"><p className="text-sm font-medium">{tenant.name} <span className="text-muted">({tenant.slug})</span></p><p className="text-xs text-muted">{tenant.plan} · {tenant.usage.workflow_runs} runs · {tenant.usage.model_tokens.toLocaleString()} tokens · {tenant.usage.active_users} users</p></div>
          <Badge tone={tenant.status === "active" ? "ok" : "warn"}>{tenant.status}</Badge>
          <Button size="xs" loading={runRetention.isPending} onClick={() => runRetention.mutate(tenant.tenant_id)}>Run retention</Button>
          <Button size="xs" onClick={() => { setSupportTenant(tenant.tenant_id); setTab("support"); }}>Support access</Button>
        </div>)}</div>
      </Card>
      <Card><CardHeader title="Deletion requests" subtitle="Purge permanently deletes workspace rows. Confirm the exact workspace slug." />
        {deletions.isError ? <div className="p-4"><ErrorState error={deletions.error} onRetry={() => deletions.refetch()} /></div> : <div className="divide-y divide-line">
          {(deletions.data?.items ?? []).filter((item) => ["requested", "cleanup_pending"].includes(item.status)).map((item) => <div key={item.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
            <div className="min-w-48 flex-1"><p className="text-sm font-medium">{item.tenant_slug}</p><p className="text-xs text-muted">Requested by {item.requested_by_email} · {new Date(item.requested_at).toLocaleString()}</p></div>
            <Button size="xs" variant="danger" loading={purge.isPending} onClick={() => {
              const confirmation = window.prompt(`Permanently purge all tenant data. Type ${item.tenant_slug} to continue.`);
              if (confirmation === item.tenant_slug) purge.mutate({ id: item.id, slug: item.tenant_slug });
            }}>{item.status === "cleanup_pending" ? "Finish file cleanup" : "Purge data"}</Button>
          </div>)}
          {!deletions.isPending && !deletions.data?.items.some((item) => ["requested", "cleanup_pending"].includes(item.status)) ? <p className="p-4 text-sm text-muted">No pending deletion requests.</p> : null}
        </div>}
      </Card>
    </> : null}

    {tab === "health" ? health.isPending ? <Skeleton className="h-48" /> : health.isError ? <ErrorState error={health.error} onRetry={() => health.refetch()} /> : <>
      <Card><CardHeader title="Queue and workers" subtitle={`Snapshot ${dateTime(health.data.generated_at)}`} actions={<Button size="xs" onClick={() => health.refetch()} loading={health.isFetching}>Refresh</Button>} />
        <div className="grid gap-4 p-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <p>Queued: <b>{health.data.queue.queued}</b></p>
          <p>Running: <b>{health.data.queue.running}</b></p>
          <p>Dead/failed: <b className={health.data.queue.dead ? "text-bad" : ""}>{health.data.queue.dead}</b></p>
          <p>Oldest queued: <b>{health.data.queue.oldest_queued_age_s !== null ? `${num(health.data.queue.oldest_queued_age_s)}s` : "None"}</b></p>
          <p>Live workers: <b>{health.data.workers.live} / {health.data.workers.total}</b></p>
          <p>Stuck running jobs: <b className={health.data.stuck_running_jobs ? "text-bad" : ""}>{health.data.stuck_running_jobs}</b></p>
          <p>Webhook failures: <b className={health.data.webhook_delivery_failures ? "text-bad" : ""}>{health.data.webhook_delivery_failures}</b></p>
          <p>Model: <span className="inline-flex items-center gap-1.5"><StatusDot status={health.data.model.ok ? "ok" : "down"} />{health.data.model.provider} {health.data.model.ok ? "ready" : "unavailable"}</span></p>
        </div>
      </Card>
      <Card><CardHeader title="Workers" />
        <div className="divide-y divide-line">{health.data.workers.items.map((worker) => <div key={worker.worker_id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
          <span className="min-w-40 flex-1 font-mono text-xs text-ink">{worker.worker_id}</span>
          <span className="text-xs text-muted">Last heartbeat {ago(worker.last_seen)}</span>
          <span className="text-xs text-muted">{Object.entries(worker.info ?? {}).map(([key, value]) => `${key}=${String(value)}`).join(" · ")}</span>
        </div>)}{!health.data.workers.items.length ? <p className="p-4 text-sm text-muted">No live worker heartbeat in the last 120 seconds.</p> : null}</div>
      </Card>
      <Card><CardHeader title="Model provider" />
        <div className="space-y-1 p-4 text-sm">
          <p>Provider: <b>{health.data.model.provider}</b> {health.data.model.base_url ? <span className="font-mono text-xs text-muted">{health.data.model.base_url}</span> : null}</p>
          <p>Models: {health.data.model.models.length ? health.data.model.models.map((model) => <Badge key={model} className="mr-1">{model}</Badge>) : <span className="text-warn">{health.data.model.detail ?? "none"}</span>}</p>
        </div>
      </Card>
    </> : null}

    {tab === "metrics" ? metrics.isPending ? <Skeleton className="h-48" /> : metrics.isError ? <ErrorState error={metrics.error} onRetry={() => metrics.refetch()} /> : <>
      <Card><CardHeader title="Queue metrics" subtitle={`Snapshot ${dateTime(metrics.data.generated_at)}`} actions={<Button size="xs" onClick={() => metrics.refetch()} loading={metrics.isFetching}>Refresh</Button>} />
        <div className="grid gap-4 p-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <p>Queued: <b>{metrics.data.jobs.queued}</b></p>
          <p>Running: <b>{metrics.data.jobs.running}</b></p>
          <p>Completed (24h): <b>{metrics.data.jobs.completed_24h}</b></p>
          <p>Failed (24h): <b className={metrics.data.jobs.failed_24h ? "text-bad" : ""}>{metrics.data.jobs.failed_24h}</b></p>
          <p>Dead: <b className={metrics.data.jobs.dead ? "text-bad" : ""}>{metrics.data.jobs.dead}</b></p>
          <p>Failed: <b>{metrics.data.jobs.failed}</b></p>
          <p>Oldest queued: <b>{metrics.data.queue_age_s !== null ? `${num(metrics.data.queue_age_s)}s` : "None"}</b></p>
          <p>Workflow runs (24h): <b>{metrics.data.workflow_runs_24h}</b></p>
          <p>Webhook failures: <b className={metrics.data.webhook_failures ? "text-bad" : ""}>{metrics.data.webhook_failures}</b></p>
        </div>
      </Card>
      <Card><CardHeader title="Metering ledger this month" subtitle="Aggregated usage rows across every workspace." />
        <div className="divide-y divide-line">{Object.entries(metrics.data.ledger_month).map(([kind, total]) => <div key={kind} className="flex items-center justify-between px-4 py-3 text-sm"><span className="text-ink-2">{kind.replaceAll("_", " ")}</span><span className="tabular-nums">{num(total)}</span></div>)}{!Object.keys(metrics.data.ledger_month).length ? <p className="p-4 text-sm text-muted">No ledger rows this month.</p> : null}</div>
      </Card>
    </> : null}

    {tab === "dead-letter" ? deadLetters.isPending ? <Skeleton className="h-48" /> : deadLetters.isError ? <ErrorState error={deadLetters.error} onRetry={() => deadLetters.refetch()} /> : <Card><CardHeader title="Dead-letter jobs" subtitle="Retry requeues the original job with its attempts reset. Inspect the last error before retrying." actions={<Button size="xs" onClick={() => deadLetters.refetch()} loading={deadLetters.isFetching}>Refresh</Button>} />
      <div className="divide-y divide-line">{deadLetters.data.items.map((job) => <div key={job.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
        <div className="min-w-56 flex-1">
          <p className="text-sm font-medium text-ink">{job.type} <span className="font-mono text-xs text-muted">{job.id.slice(0, 8)}</span></p>
          <p className="text-xs text-muted">{tenantName(job.tenant_id)} · attempts {job.attempts}/{job.max_attempts} · {dateTime(job.finished_at ?? job.created_at)}</p>
          {job.last_error ? <p className="mt-0.5 break-all text-xs text-bad">{job.last_error}</p> : null}
        </div>
        <Badge tone={job.status === "dead" ? "bad" : "warn"}>{job.status}</Badge>
        <Button size="xs" loading={retryJob.isPending} onClick={() => retryJob.mutate(job.id)}>Retry</Button>
      </div>)}{!deadLetters.data.items.length ? <p className="p-4 text-sm text-muted">No dead-letter jobs.</p> : null}</div>
    </Card> : null}

    {tab === "webhooks" ? failures.isPending ? <Skeleton className="h-48" /> : failures.isError ? <ErrorState error={failures.error} onRetry={() => failures.refetch()} /> : <Card><CardHeader title="Webhook delivery failures" subtitle="Terminal failed and dead deliveries. Retries are automatic for transport, 429 and 5xx failures until the attempt budget is exhausted." actions={<Button size="xs" onClick={() => failures.refetch()} loading={failures.isFetching}>Refresh</Button>} />
      <div className="divide-y divide-line">{failures.data.items.map((item) => <div key={item.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
        <div className="min-w-56 flex-1">
          <p className="text-sm font-medium text-ink">{item.event_type}</p>
          <p className="text-xs text-muted">{tenantName(item.tenant_id)} · attempts {item.attempts} · HTTP {item.response_status ?? "—"} · {dateTime(item.created_at)}</p>
          {item.last_error ? <p className="mt-0.5 break-all text-xs text-bad">{item.last_error}</p> : null}
        </div>
        <Badge tone="bad">failed</Badge>
      </div>)}{!failures.data.items.length ? <p className="p-4 text-sm text-muted">No failed deliveries.</p> : null}</div>
    </Card> : null}

    {tab === "audit" ? <Card><CardHeader title="Audit search" subtitle="Search operator and workspace audit events by action prefix." />
      <div className="flex flex-wrap items-end gap-3 p-4">
        <Field label="Action prefix" className="w-64"><Input value={auditAction} onChange={(e) => setAuditAction(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") setAuditFilter(auditAction); }} placeholder="tenant.support_access" /></Field>
        <Button loading={audit.isFetching} onClick={() => setAuditFilter(auditAction)}>Search</Button>
      </div>
      {audit.isPending ? <Skeleton className="m-4 h-40" /> : audit.isError ? <ErrorState error={audit.error} onRetry={() => audit.refetch()} /> : <div className="divide-y divide-line">{audit.data.items.map((event) => <div key={event.id} className="px-4 py-3">
        <p className="text-sm text-ink"><span className="font-medium">{event.action}</span> <span className="text-muted">· {event.entity} {event.entity_id ? event.entity_id.slice(0, 8) : ""}</span></p>
        <p className="text-xs text-muted">{tenantName(event.tenant_id)} · {event.actor_type} {event.actor_id ? event.actor_id.slice(0, 8) : ""} · {dateTime(event.created_at)}</p>
        {event.detail ? <pre className="mt-1 max-h-24 overflow-auto rounded bg-surface-2 p-2 text-[11px] text-ink-2">{JSON.stringify(event.detail, null, 2)}</pre> : null}
      </div>)}{!audit.data.items.length ? <p className="p-4 text-sm text-muted">No audit events matched.</p> : null}</div>}
    </Card> : null}

    {tab === "support" ? <>
      <Card><CardHeader title="Grant read-only support access" subtitle="Access is token-scoped, time-limited, and audited on grant and read. Tokens never grant write access." />
        <div className="grid gap-3 p-4 md:grid-cols-2">
          <Field label="Workspace">
            <Select value={supportTenant} onChange={(e) => setSupportTenant(e.target.value)}>
              <option value="">Select workspace</option>
              {operations.data?.tenants.map((tenant) => <option key={tenant.tenant_id} value={tenant.tenant_id}>{tenant.name} ({tenant.slug})</option>)}
            </Select>
          </Field>
          <Field label="Duration">
            <Select value={String(supportMinutes)} onChange={(e) => setSupportMinutes(Number(e.target.value))}>
              <option value="30">30 minutes</option>
              <option value="60">60 minutes</option>
              <option value="120">2 hours</option>
              <option value="240">4 hours</option>
            </Select>
          </Field>
          <Field label="Reason (minimum 10 characters)" className="md:col-span-2">
            <Textarea rows={2} value={supportReason} onChange={(e) => setSupportReason(e.target.value)} placeholder="Customer ticket reference and why read-only access is needed" />
          </Field>
          <div className="md:col-span-2">
            <Button variant="primary" loading={grantSupport.isPending} disabledReason={!supportTenant ? "Select a workspace" : supportReason.trim().length < 10 ? "Enter a reason of at least 10 characters" : null} onClick={() => grantSupport.mutate(undefined)}>Grant support access</Button>
          </div>
        </div>
      </Card>
      {supportGrant ? <Card><CardHeader title="Granted token" subtitle={`${supportGrant.scope} · expires ${dateTime(supportGrant.expires_at)}`} />
        <div className="space-y-2 p-4">
          <code className="block break-all rounded bg-surface-2 p-3 text-xs">{supportGrant.token}</code>
          <div className="flex flex-wrap gap-2">
            <Button size="xs" onClick={() => { void navigator.clipboard.writeText(supportGrant.token); }}>Copy token</Button>
            <Button size="xs" loading={readSupport.isPending} onClick={() => readSupport.mutate(supportGrant.token)}>Read read-only summary</Button>
          </div>
          <p className="text-xs text-muted">The token is held in this browser tab only. Sharing it grants read-only summary access until it expires or the signing key rotates.</p>
        </div>
      </Card> : null}
      {supportView ? <Card><CardHeader title="Read-only workspace summary" subtitle={`${supportView.tenant.name} (${supportView.tenant.slug}) · ${supportView.scope} · expires ${dateTime(supportView.expires_at)}`} />
        <div className="divide-y divide-line">
          <div className="flex items-center justify-between px-4 py-3 text-sm"><span className="text-ink-2">Plan</span><span className="font-medium">{supportView.usage.plan}</span></div>
          {Object.entries(supportView.usage.usage).filter(([, value]) => typeof value === "number").map(([key, value]) => <div key={key} className="flex items-center justify-between px-4 py-3 text-sm"><span className="text-ink-2">{key.replaceAll("_", " ")}</span><span className="font-medium tabular-nums">{num(value as number)}</span></div>)}
        </div>
      </Card> : null}
    </> : null}
  </div>;
}
