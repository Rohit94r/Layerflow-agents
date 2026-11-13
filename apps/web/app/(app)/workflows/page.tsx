"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { WorkflowBuilder, type WorkflowSummary } from "@/components/workflow-builder";
import { get, post } from "@/lib/api";
import { useAction, useMe } from "@/lib/hooks";

type Pack = { id: string; slug: string; name: string; installed: boolean; manifest: { business_outcome?: string; version?: string } };

export default function WorkflowsPage() {
  const me = useMe();
  const packs = useQuery({ queryKey: ["workflow-packs"], queryFn: () => get<{ items: Pack[] }>("/workflow-packs") });
  const workflows = useQuery({ queryKey: ["workflows"], queryFn: () => get<{ items: WorkflowSummary[] }>("/workflows") });
  const [editing, setEditing] = useState<WorkflowSummary | null>(null);
  const isAdmin = me.data ? ["owner", "admin"].includes(me.data.user.role) : false;
  const install = useAction((slug: string) => post(`/workflow-packs/${slug}/install`), { success: "Pack enabled", invalidate: [["workflow-packs"], ["workflows"]] });
  const run = useAction((workflow: WorkflowSummary) => post(`/workflows/${workflow.id}/runs`, {
    input: workflow.slug.includes("college")
      ? { record: { institution_name: "Example College", location: "Pune", programs: ["MBA", "BBA"], evidence: [] } }
      : { data: { name: "Example record", url: "https://example.org" } },
  }), { success: "Workflow run queued", invalidate: [["runs"]] });

  const edit = (workflow: WorkflowSummary) => {
    setEditing(workflow);
    requestAnimationFrame(() => document.getElementById("workflow-builder")?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };

  return <div className="space-y-5">
    <PageHeader title="Workflows" subtitle="Install versioned packs, compose a constrained DAG, inspect the preview and publish validated workflow versions." />
    {packs.isPending ? <Skeleton className="h-32" /> : packs.isError ? <ErrorState error={packs.error} onRetry={() => packs.refetch()} /> : <div className="grid gap-3 md:grid-cols-2">
      {packs.data.items.map((pack) => <Card key={pack.id}>
        <CardHeader title={pack.name} subtitle={`${pack.slug} · v${pack.manifest.version ?? "1.0.0"}`} actions={<Button size="xs" onClick={() => install.mutate(pack.slug)} disabled={pack.installed} disabledReason={pack.installed ? "Already enabled" : undefined}>{pack.installed ? "Enabled" : "Enable pack"}</Button>} />
        <p className="p-4 text-sm text-ink-2">{pack.manifest.business_outcome}</p>
      </Card>)}
    </div>}

    {me.isPending ? <Skeleton className="h-64" /> : isAdmin ? <WorkflowBuilder editing={editing} onSaved={() => setEditing(null)} onCancel={() => setEditing(null)} /> : <Card>
      <CardHeader title="Visual workflow builder" subtitle="Owners and admins can publish workflow versions." />
      <p className="p-4 text-sm text-muted">Your role can inspect and run workflows but cannot create or publish new versions.</p>
    </Card>}

    <Card>
      <CardHeader title="Workspace workflows" subtitle="Run IDs and step history are available in Runs. Editing a workflow publishes a new immutable version." />
      {workflows.isPending ? <Skeleton className="m-4 h-24" /> : workflows.isError ? <ErrorState error={workflows.error} onRetry={() => workflows.refetch()} /> : workflows.data.items.length ? <div className="divide-y divide-line">
        {workflows.data.items.map((workflow) => <div key={workflow.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
          <div className="min-w-0 flex-1"><p className="text-sm font-medium text-ink">{workflow.name}</p><p className="text-xs text-muted">{workflow.slug} · version {workflow.version}</p></div>
          <Badge tone={workflow.enabled ? "ok" : "neutral"}>{workflow.enabled ? "enabled" : "paused"}</Badge>
          {isAdmin ? <Button size="xs" onClick={() => edit(workflow)}>Edit graph</Button> : null}
          <Button size="xs" onClick={() => run.mutate(workflow)} loading={run.isPending && run.variables?.id === workflow.id}>Run sample</Button>
        </div>)}
      </div> : <EmptyState title="No workflows yet" body="Enable a workflow pack or publish a code-backed workflow above." />}
    </Card>
  </div>;
}
