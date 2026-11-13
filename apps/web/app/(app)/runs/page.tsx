"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorState, PageHeader, Skeleton, Textarea } from "@/components/ui";
import { get, post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";

type Approval = { id: string; step_key: string; status: string; requested_action: Record<string, unknown> };
type Run = { id: string; status: string; cancel_requested: boolean; trigger_type: string; input: Record<string, unknown>; output: Record<string, unknown> | null; error: string | null; created_at: string; approvals: Approval[]; steps: { step_key: string; step_type: string; status: string; attempts: number; error: string | null }[] };

export default function RunsPage() {
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => get<{ items: { id: string }[] }>("/runs"), refetchInterval: 5000 });
  const [selected, setSelected] = useState<string | null>(null);
  const detail = useQuery({ queryKey: ["run", selected], queryFn: () => get<{ run: Run; steps: Run["steps"]; approvals: Approval[] }>(`/runs/${selected}`), enabled: Boolean(selected), refetchInterval: 3000 });
  const decide = useAction(({ runId, approvalId, decision }: { runId: string; approvalId: string; decision: "approve" | "reject" }) => post(`/runs/${runId}/approvals/${approvalId}`, { decision }), { success: "Approval decision recorded", invalidate: [["runs"], ["run", selected]] });
  const cancel = useAction((runId: string) => post(`/runs/${runId}/cancel`), { success: "Cancellation requested", invalidate: [["runs"], ["run", selected]] });

  return <div className="space-y-4">
    <PageHeader title="Runs and approvals" subtitle="Inspect asynchronous workflow steps and review gated actions." />
    {runs.isPending ? <Skeleton className="h-40" /> : runs.isError ? <ErrorState error={runs.error} onRetry={() => runs.refetch()} /> : runs.data.items.length ? <div className="grid gap-4 lg:grid-cols-[minmax(220px,0.8fr)_minmax(0,1.5fr)]">
      <Card><CardHeader title="Recent runs" />{runs.data.items.map((run) => <button type="button" key={run.id} onClick={() => setSelected(run.id)} className={`block w-full border-b border-line px-4 py-3 text-left text-xs ${selected === run.id ? "bg-accent-soft" : "hover:bg-surface-2"}`}><span className="block truncate font-mono text-ink">{run.id}</span></button>)}</Card>
      <Card>{detail.isPending ? <Skeleton className="m-4 h-32" /> : detail.isError ? <ErrorState error={detail.error} onRetry={() => detail.refetch()} /> : detail.data ? <>
        <CardHeader title="Run detail" subtitle={`${detail.data.run.trigger_type} · ${dateTime(detail.data.run.created_at)}`} actions={<div className="flex items-center gap-2"><Badge tone={detail.data.run.status === "completed" ? "ok" : detail.data.run.status === "failed" ? "bad" : "neutral"}>{detail.data.run.status}</Badge>{["queued", "running", "retrying", "waiting_approval"].includes(detail.data.run.status) ? <Button size="xs" variant="danger" onClick={() => cancel.mutate(detail.data.run.id)} loading={cancel.isPending}>Cancel</Button> : null}</div>} />
        <div className="space-y-3 p-4">
          {detail.data.run.error ? <p className="rounded bg-bad-soft p-3 text-xs text-bad">{detail.data.run.error}</p> : null}
          <div><p className="mb-1 text-xs font-semibold text-ink">Steps</p>{detail.data.steps.map((step) => <div key={step.step_key} className="flex items-center gap-2 border-b border-line py-2 text-xs"><span className="font-medium text-ink">{step.step_key}</span><span className="text-muted">{step.step_type} · {step.status} · attempts {step.attempts}</span>{step.error ? <span className="text-bad">{step.error}</span> : null}</div>)}</div>
          {detail.data.approvals.filter((approval) => approval.status === "pending").map((approval) => <ApprovalPanel key={approval.id} runId={selected!} approval={approval} onDecide={(decision) => decide.mutate({ runId: selected!, approvalId: approval.id, decision })} pending={decide.isPending} />)}
          <details><summary className="cursor-pointer text-xs font-medium text-ink">Input and output JSON</summary><pre className="mt-2 max-h-72 overflow-auto rounded bg-surface-2 p-3 text-[11px] text-ink-2">{JSON.stringify({ input: detail.data.run.input, output: detail.data.run.output }, null, 2)}</pre></details>
        </div>
      </> : <EmptyState title="Select a run" body="Choose a run to inspect steps and approvals." />}</Card>
    </div> : <EmptyState title="No runs yet" body="Start a workflow from the Workflows page." />}
  </div>;
}

function ApprovalPanel({ runId, approval, onDecide, pending }: { runId: string; approval: Approval; onDecide: (decision: "approve" | "reject") => void; pending: boolean }) {
  const [note, setNote] = useState("");
  return <div className="rounded-md border border-warn/40 bg-warn-soft p-3">
    <p className="text-sm font-semibold text-ink">Approval required · {approval.step_key}</p>
    <pre className="my-2 max-h-40 overflow-auto text-[11px] text-ink-2">{JSON.stringify(approval.requested_action, null, 2)}</pre>
    <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Decision note (optional)" />
    <div className="mt-2 flex gap-2"><Button size="xs" variant="primary" onClick={() => onDecide("approve")} loading={pending}>Approve and continue</Button><Button size="xs" variant="danger" onClick={() => onDecide("reject")} loading={pending}>Reject</Button></div>
    <span className="sr-only">Run {runId}</span>
  </div>;
}
