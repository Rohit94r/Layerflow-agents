"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, CardHeader, ErrorState, Field, Input, PageHeader, Select, Skeleton } from "@/components/ui";
import { get, post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";

type Workflow = { id: string; name: string; enabled: boolean };
type TriggerConfig = {
  interval_minutes?: number;
  run_at_local?: string;
  weekdays?: number[];
  record_type?: string;
  actions?: string[];
  source_workflow_id?: string | null;
  allow_self?: boolean;
  failure_notify?: boolean;
};
type Automation = {
  id: string;
  name: string;
  tenant_workflow_id: string;
  enabled: boolean;
  trigger_type: string;
  trigger_config: TriggerConfig;
  timezone: string;
  next_run_at: string | null;
  last_run_at: string | null;
};
type TriggerType = "interval" | "poll" | "daily" | "weekly" | "webhook" | "record_change" | "workflow_completed";
type RecordAction = "created" | "updated" | "deleted";

const TRIGGER_LABELS: Record<string, string> = {
  interval: "Interval",
  poll: "Polling",
  daily: "Daily",
  weekly: "Weekdays",
  webhook: "Signed webhook",
  record_change: "Record change",
  workflow_completed: "Workflow completed",
};

export default function AutomationsPage() {
  const workflows = useQuery({ queryKey: ["workflows"], queryFn: () => get<{ items: Workflow[] }>("/workflows") });
  const automations = useQuery({ queryKey: ["automations"], queryFn: () => get<{ items: Automation[] }>("/automations") });
  const [workflowId, setWorkflowId] = useState("");
  const [name, setName] = useState("");
  const [triggerType, setTriggerType] = useState<TriggerType>("daily");
  const [minutes, setMinutes] = useState(60);
  const [runAt, setRunAt] = useState("09:00");
  const [recordType, setRecordType] = useState("article");
  const [recordActions, setRecordActions] = useState<RecordAction[]>(["created", "updated"]);
  const [sourceWorkflowId, setSourceWorkflowId] = useState("");
  const [allowSelf, setAllowSelf] = useState(false);
  const [failureNotify, setFailureNotify] = useState(false);
  const [maxRunsPerDay, setMaxRunsPerDay] = useState(24);
  const [concurrencyLimit, setConcurrencyLimit] = useState(1);
  const [webhookSecret, setWebhookSecret] = useState<{ url: string; secret: string } | null>(null);
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;

  const missingConfig = !workflowId || (triggerType === "record_change" && !recordType.trim());

  const create = useAction(
    () => post<{ webhook_url?: string; signing_secret?: string }>("/automations", {
      tenant_workflow_id: workflowId,
      name,
      trigger_type: triggerType,
      interval_minutes: minutes,
      run_at_local: runAt,
      timezone,
      record_type: triggerType === "record_change" ? recordType.trim() : null,
      record_actions: recordActions,
      source_workflow_id: triggerType === "workflow_completed" && sourceWorkflowId ? sourceWorkflowId : null,
      allow_self_trigger: allowSelf,
      failure_notify: failureNotify,
      max_runs_per_day: maxRunsPerDay,
      concurrency_limit: concurrencyLimit,
    }),
    {
      success: "Automation created paused",
      invalidate: [["automations"]],
      onSuccess: (result) => {
        setName("");
        if (result.signing_secret && result.webhook_url) setWebhookSecret({ url: result.webhook_url, secret: result.signing_secret });
      },
    },
  );
  const action = useAction(({ id, action }: { id: string; action: "pause" | "resume" }) => post(`/automations/${id}/${action}`), {
    success: "Schedule updated",
    invalidate: [["automations"]],
  });

  const workflowName = (id: string | null | undefined) => workflows.data?.items.find((workflow) => workflow.id === id)?.name ?? "any workflow";

  const summary = (item: Automation) => {
    const config = item.trigger_config;
    switch (item.trigger_type) {
      case "interval":
        return `Every ${config.interval_minutes} minutes · ${item.timezone} · next ${dateTime(item.next_run_at)}`;
      case "poll":
        return `Poll every ${config.interval_minutes} minutes · ${item.timezone} · next ${dateTime(item.next_run_at)}`;
      case "webhook":
        return "Signed inbound webhook";
      case "record_change":
        return `When ${config.record_type} records are ${(config.actions ?? []).join(", ")}`;
      case "workflow_completed":
        return `When ${workflowName(config.source_workflow_id)} completes${config.allow_self ? " (self-trigger allowed)" : ""}`;
      default:
        return `${config.weekdays?.length === 5 ? "Weekdays" : "Daily"} at ${config.run_at_local} · ${item.timezone} · next ${dateTime(item.next_run_at)}`;
    }
  };

  return <div className="space-y-4">
    <PageHeader title="Automations" subtitle="Schedule interval, polling, calendar, record-change, workflow-completion or signed webhook triggers. New automations start paused." />
    <Card><CardHeader title="Create trigger" subtitle="Limits are stored per workspace. Failure notifications send a debounced operator alert when the triggered workflow fails." />
      <div className="grid gap-3 p-4 md:grid-cols-3">
        <Field label="Automation name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Workflow"><Select value={workflowId} onChange={(e) => setWorkflowId(e.target.value)}><option value="">Select workflow</option>{workflows.data?.items.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</Select></Field>
        <Field label="Trigger">
          <Select value={triggerType} onChange={(e) => setTriggerType(e.target.value as TriggerType)}>
            <option value="daily">Daily</option>
            <option value="weekly">Weekdays</option>
            <option value="interval">Interval</option>
            <option value="poll">Polling interval</option>
            <option value="record_change">Record change</option>
            <option value="workflow_completed">Workflow completed</option>
            <option value="webhook">Signed webhook</option>
          </Select>
        </Field>
        {triggerType === "interval" || triggerType === "poll" ? <Field label="Interval (minutes)"><Input type="number" min={5} max={10080} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} /></Field> : null}
        {triggerType === "daily" || triggerType === "weekly" ? <Field label={`Local time (${timezone})`}><Input type="time" value={runAt} onChange={(e) => setRunAt(e.target.value)} /></Field> : null}
        {triggerType === "record_change" ? <>
          <Field label="Record type" hint="For example article, publication or a pack record"><Input value={recordType} onChange={(e) => setRecordType(e.target.value)} placeholder="article" /></Field>
          <Field label="Record actions">
            <div className="flex flex-wrap gap-3 pt-1.5 text-xs text-ink-2">
              {(["created", "updated", "deleted"] as RecordAction[]).map((value) => <label key={value} className="inline-flex items-center gap-1.5">
                <input type="checkbox" className="accent-accent" checked={recordActions.includes(value)} onChange={(e) => setRecordActions(e.target.checked ? [...recordActions, value] : recordActions.filter((item) => item !== value))} />
                {value}
              </label>)}
            </div>
          </Field>
        </> : null}
        {triggerType === "workflow_completed" ? <>
          <Field label="Source workflow" hint="Leave blank to trigger on any workflow completing">
            <Select value={sourceWorkflowId} onChange={(e) => setSourceWorkflowId(e.target.value)}><option value="">Any workflow</option>{workflows.data?.items.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</Select>
          </Field>
          <Field label="Self-trigger">
            <label className="flex items-center gap-2 pt-1.5 text-xs text-ink-2"><input type="checkbox" className="accent-accent" checked={allowSelf} onChange={(e) => setAllowSelf(e.target.checked)} /> Allow a workflow to trigger itself</label>
          </Field>
        </> : null}
        {triggerType === "webhook" ? <p className="self-end text-xs text-muted">A one-time signing secret will be shown after creation.</p> : null}
        <Field label="Failure notification">
          <label className="flex items-center gap-2 pt-1.5 text-xs text-ink-2"><input type="checkbox" className="accent-accent" checked={failureNotify} onChange={(e) => setFailureNotify(e.target.checked)} /> Emit a failure event for this automation</label>
        </Field>
        <Field label="Max runs per day"><Input type="number" min={1} max={1000} value={maxRunsPerDay} onChange={(e) => setMaxRunsPerDay(Number(e.target.value))} /></Field>
        <Field label="Concurrency limit"><Input type="number" min={1} max={32} value={concurrencyLimit} onChange={(e) => setConcurrencyLimit(Number(e.target.value))} /></Field>
        <div className="self-end">
          <Button variant="primary" onClick={() => create.mutate(undefined)} loading={create.isPending} disabledReason={!name.trim() ? "Enter an automation name" : missingConfig ? "Select a workflow for this trigger" : triggerType === "record_change" && !recordActions.length ? "Select at least one record action" : null}>Create paused automation</Button>
        </div>
      </div>
      {webhookSecret ? <div className="mx-4 mb-4 rounded border border-warn/40 bg-warn-soft p-3"><p className="text-sm font-semibold">Copy this inbound webhook secret now</p><code className="mt-2 block break-all text-xs">{webhookSecret.secret}</code><p className="mt-2 break-all text-xs">POST to {webhookSecret.url}</p><Button size="xs" className="mt-2" onClick={() => { void navigator.clipboard.writeText(webhookSecret.secret); }}>Copy secret</Button></div> : null}
    </Card>
    <Card><CardHeader title="Workspace automations" />
      {automations.isPending ? <Skeleton className="m-4 h-24" /> : automations.isError ? <ErrorState error={automations.error} onRetry={() => automations.refetch()} /> : <div className="divide-y divide-line">
        {automations.data.items.map((a) => <div key={a.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium text-ink">{a.name}</p>
            <p className="text-xs text-muted">{summary(a)}</p>
            {a.trigger_config.failure_notify ? <p className="mt-0.5 text-[11px] text-warn">Failure notifications enabled</p> : null}
          </div>
          <Badge tone="neutral">{TRIGGER_LABELS[a.trigger_type] ?? a.trigger_type}</Badge>
          <Badge tone={a.enabled ? "ok" : "neutral"}>{a.enabled ? "active" : "paused"}</Badge>
          <Button size="xs" onClick={() => action.mutate({ id: a.id, action: a.enabled ? "pause" : "resume" })} loading={action.isPending}>{a.enabled ? "Pause" : "Resume"}</Button>
        </div>)}
        {!automations.data.items.length ? <p className="p-4 text-sm text-muted">No automations yet. Create one above; it starts paused until resumed.</p> : null}
      </div>}
    </Card>
  </div>;
}
