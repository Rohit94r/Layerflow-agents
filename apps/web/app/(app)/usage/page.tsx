"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Banner, Button, Card, CardHeader, ErrorState, Field, Input, PageHeader, Skeleton } from "@/components/ui";
import { apiUrl, get, post, put } from "@/lib/api";
import { useAction } from "@/lib/hooks";

type Usage = {
  tenant_slug: string;
  period_start: string;
  plan: string;
  usage: Record<string, number | Record<string, number>>;
  limits: Record<string, number>;
};

type Retention = {
  audit_days: number;
  job_days: number;
  model_run_output_days: number;
  feed_item_days: number;
  webhook_delivery_days: number;
};

const LABELS: Record<string, string> = {
  active_users: "Active team members",
  workflow_runs: "Workflow runs this month",
  concurrent_workflows: "Currently active workflows",
  model_tokens: "Model tokens this month",
  knowledge_bytes: "Knowledge storage (bytes)",
  scheduled_automations: "Enabled automations",
  jobs: "Queued jobs this month",
};

const LIMIT_KEYS: Record<string, string> = {
  active_users: "max_active_users",
  workflow_runs: "max_monthly_workflow_runs",
  concurrent_workflows: "max_concurrent_workflows",
  model_tokens: "max_monthly_model_tokens",
  knowledge_bytes: "max_knowledge_bytes",
  scheduled_automations: "max_scheduled_automations",
};

const LEDGER_LABELS: Record<string, string> = {
  workflow_run: "Reserved workflow runs",
  model_token: "Model tokens",
  knowledge_byte: "Knowledge bytes",
};

const RETENTION_LABELS: Record<keyof Retention, { label: string; hint: string; min: number }> = {
  audit_days: { label: "Audit log (days)", hint: "Operator and workspace audit events", min: 7 },
  job_days: { label: "Finished jobs (days)", hint: "Completed, failed and dead queue jobs", min: 1 },
  model_run_output_days: { label: "Model run output (days)", hint: "Stored provider responses", min: 1 },
  feed_item_days: { label: "Feed items (days)", hint: "Ingested discovery items", min: 1 },
  webhook_delivery_days: { label: "Webhook deliveries (days)", hint: "Terminal outbound delivery history", min: 1 },
};

export default function UsagePage() {
  const query = useQuery({ queryKey: ["usage"], queryFn: () => get<Usage>("/usage") });
  const retention = useQuery({ queryKey: ["retention"], queryFn: () => get<{ retention: Retention }>("/settings/retention") });
  const [policy, setPolicy] = useState<Retention | null>(null);
  useEffect(() => {
    if (retention.data) setPolicy(retention.data.retention);
  }, [retention.data]);

  const deletion = useAction(() => post("/settings/deletion-request"), { success: "Workspace suspended and deletion request sent to the platform operator", invalidate: [["usage"]] });
  const saveRetention = useAction((body: Retention) => put<{ retention: Retention }>("/settings/retention", body), {
    success: "Retention policy saved",
    invalidate: [["retention"]],
  });

  return <div className="space-y-4">
    <PageHeader title="Usage & limits" subtitle="Measured workspace activity for the current calendar month, transactional reservation ledger, and data retention." />
    {query.isPending ? <Skeleton className="h-48" /> : query.isError ? <ErrorState error={query.error} onRetry={() => query.refetch()} /> : (() => {
      const numericUsage = Object.entries(query.data.usage).filter(([key, value]) => typeof value === "number" && key !== "workflow_runs_reserved" && key !== "ledger");
      const ledger = (query.data.usage.ledger ?? {}) as Record<string, number>;
      const reserved = typeof query.data.usage.workflow_runs_reserved === "number" ? query.data.usage.workflow_runs_reserved : 0;
      return <>
        <Card><CardHeader title={`Plan: ${query.data.plan}`} subtitle={`Period starts ${new Date(query.data.period_start).toLocaleDateString()}`} />
          <div className="divide-y divide-line">
            {numericUsage.map(([key, value]) => {
              const limit = query.data.limits[LIMIT_KEYS[key] ?? ""];
              return <div key={key} className="flex items-center justify-between gap-4 px-4 py-3 text-sm">
                <span className="text-ink-2">{LABELS[key] ?? key}</span>
                <span className="font-medium tabular-nums text-ink">{(value as number).toLocaleString()}{limit ? ` / ${limit.toLocaleString()}` : ""}</span>
              </div>;
            })}
          </div>
        </Card>
        <Card><CardHeader title="Reservation ledger" subtitle="Append-only usage rows written in the same transaction as each admitted workflow run." />
          <div className="divide-y divide-line">
            <div className="flex items-center justify-between gap-4 px-4 py-3 text-sm">
              <span className="text-ink-2">Reserved workflow runs this month</span>
              <span className="font-medium tabular-nums text-ink">{reserved.toLocaleString()}</span>
            </div>
            {Object.entries(ledger).map(([kind, total]) => <div key={kind} className="flex items-center justify-between gap-4 px-4 py-3 text-sm">
              <span className="text-ink-2">{LEDGER_LABELS[kind] ?? kind.replaceAll("_", " ")}</span>
              <span className="font-medium tabular-nums text-ink">{total.toLocaleString()}</span>
            </div>)}
            {!Object.keys(ledger).length ? <p className="px-4 py-3 text-sm text-muted">No ledger rows this month.</p> : null}
          </div>
        </Card>
        <Card><CardHeader title="Data retention" subtitle="Applied by the maintenance worker for this workspace. Defaults are shown when no override is stored." />
          {retention.isPending || !policy ? <Skeleton className="m-4 h-32" /> : retention.isError ? <ErrorState error={retention.error} onRetry={() => retention.refetch()} /> : <div className="space-y-4 p-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {(Object.keys(RETENTION_LABELS) as (keyof Retention)[]).map((key) => <Field key={key} label={RETENTION_LABELS[key].label} hint={RETENTION_LABELS[key].hint}>
                <Input
                  type="number"
                  min={RETENTION_LABELS[key].min}
                  max={3650}
                  value={policy[key]}
                  onChange={(e) => setPolicy({ ...policy, [key]: Number(e.target.value) })}
                />
              </Field>)}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="primary" loading={saveRetention.isPending} onClick={() => saveRetention.mutate(policy)} disabledReason={Object.values(policy).some((value) => !Number.isFinite(value) || value < 1) ? "Enter a positive day count for every policy" : null}>Save retention policy</Button>
              <p className="text-xs text-muted">Longer retention increases storage and exposure; shorter retention can remove audit evidence.</p>
            </div>
          </div>}
        </Card>
        <Card><CardHeader title="Workspace data" subtitle="Download a tenant-scoped JSON export. Authentication secrets are omitted." />
          <div className="p-4"><a className="inline-flex rounded-md bg-accent px-3 py-2 text-sm font-medium text-white" href={apiUrl("/settings/export")}>Download workspace export</a></div>
        </Card>
        <Card><CardHeader title="Delete workspace" subtitle="An owner can request deletion. The workspace will be suspended until an operator confirms the purge." />
          <div className="p-4"><Button variant="danger" onClick={() => {
            const confirmation = window.prompt(`Type ${query.data.tenant_slug} to suspend this workspace and request deletion.`);
            if (confirmation === query.data.tenant_slug) deletion.mutate(undefined);
          }} loading={deletion.isPending}>Request workspace deletion</Button></div>
        </Card>
        <Banner tone="info" title="What is not metered">
          External provider dollar costs, browser minutes, API request totals and storage outside the knowledge store are not currently metered. Ledger rows are reservation records, not invoices.
        </Banner>
      </>;
    })()}
  </div>;
}
