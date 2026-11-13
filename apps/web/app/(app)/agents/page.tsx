"use client";

import { useQuery } from "@tanstack/react-query";
import { Badge, Button, Card, CardHeader, ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { get, post } from "@/lib/api";
import { useAction } from "@/lib/hooks";

type Agent = { id: string; slug: string; name: string; description: string; enabled: boolean; config: Record<string, unknown>; versions: { id: string; version: string; execution_type: string; timeout_seconds: number; token_limit: number; lifecycle: string }[] };

export default function AgentsPage() {
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => get<{ items: Agent[] }>("/agents") });
  const enable = useAction((slug: string) => post(`/agents/${slug}/enable`, {}), { success: "Agent enabled for this workspace", invalidate: [["agents"]] });
  const disable = useAction((slug: string) => post(`/agents/${slug}/disable`, {}), { success: "Agent disabled", invalidate: [["agents"]] });
  return <div className="space-y-4">
    <PageHeader title="Agents" subtitle="Enable versioned, code-backed agent templates for this workspace." />
    <p className="rounded-md border border-line bg-surface px-4 py-3 text-xs text-ink-2">Agents run through registered handlers with schema validation and model limits. Workspace configuration cannot upload Python or shell code.</p>
    {agents.isPending ? <Skeleton className="h-40" /> : agents.isError ? <ErrorState error={agents.error} onRetry={() => agents.refetch()} /> : agents.data.items.map((agent) => {
      const latest = agent.versions[0];
      return <Card key={agent.id}>
        <CardHeader title={agent.name} subtitle={`${agent.slug} · ${agent.description}`} actions={<><Badge tone={agent.enabled ? "ok" : "neutral"}>{agent.enabled ? "enabled" : "disabled"}</Badge>{agent.enabled ? <Button size="xs" variant="ghost" onClick={() => disable.mutate(agent.slug)}>Disable</Button> : <Button size="xs" variant="primary" onClick={() => enable.mutate(agent.slug)} disabledReason={!latest ? "No active version is published" : null}>Enable</Button>}</>} />
        <div className="grid gap-3 p-4 text-xs text-ink-2 sm:grid-cols-4">
          <p>Version <strong className="text-ink">{latest?.version ?? "—"}</strong></p>
          <p>Execution <strong className="text-ink">{latest?.execution_type ?? "—"}</strong></p>
          <p>Timeout <strong className="text-ink">{latest?.timeout_seconds ?? "—"}s</strong></p>
          <p>Token limit <strong className="text-ink">{latest?.token_limit ?? "—"}</strong></p>
        </div>
      </Card>;
    })}
  </div>;
}
