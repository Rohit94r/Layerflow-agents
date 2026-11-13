"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowDown, Check, Database, Download, Plug, Workflow } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AgentGlyph, Empty, categoryOf, iconFor, usePermissions } from "@/components/platform/kit";
import { Badge, Banner, Button, Dialog, ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { get, post } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { PackageInstallResult, WorkflowPackage } from "@/lib/platform-ops-types";
import { industryLabel, useWorkspace } from "@/lib/workspace";

export default function PackagesPage() {
  const router = useRouter();
  const ws = useWorkspace();
  const perms = usePermissions();
  const [result, setResult] = useState<{ pkg: WorkflowPackage; r: PackageInstallResult } | null>(null);
  const q = useQuery({ queryKey: ["packages"], queryFn: () => get<{ items: WorkflowPackage[] }>("/packages") });
  const install = useAction((p: WorkflowPackage) => post<PackageInstallResult>(`/packages/${p.key}/install`), {
    silent: true,
    invalidate: [["packages"], ["agents"], ["pipelines"], ["datasets"], ["agents-overview"], ["workspace-dashboard"]],
    onSuccess: (r, pkg) => setResult({ pkg, r }),
  });
  return (
    <div className="mx-auto max-w-[1200px]">
      <PageHeader title="Packages" subtitle={`Ready-made agent teams with their workflows and datasets. Installing adds them to ${ws.name || "this workspace"} and never overwrites what you already have.`} />
      {install.isError ? (
        <Banner tone="bad" title="Install failed" className="mb-4">
          {install.error instanceof Error ? install.error.message : "Something went wrong"}
        </Banner>
      ) : null}
      {q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : null}
      {q.isPending ? (
        <div className="grid gap-5 md:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-80 rounded-xl" />
          ))}
        </div>
      ) : null}
      {q.data && !q.data.items.length ? <Empty title="No packages available" /> : null}
      <div className="grid gap-5 md:grid-cols-2">
        {q.data?.items.map((p) => {
          const Icon = iconFor(p.icon);
          return (
            <div key={p.key} className="flex flex-col rounded-xl border border-line bg-surface shadow-sm">
              <div className="flex items-start gap-4 p-5">
                <span className="flex size-12 shrink-0 items-center justify-center rounded-2xl bg-ink text-bg">
                  <Icon className="size-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-[15px] font-semibold text-ink">{p.name}</p>
                    <Badge>v{p.version}</Badge>
                    {p.installed ? (
                      <Badge tone="ok">
                        <Check className="size-3" /> Installed {p.installed.version !== p.version ? `v${p.installed.version}` : ""}
                      </Badge>
                    ) : null}
                  </div>
                  <p className="mt-0.5 text-[13px] text-ink-2">{p.tagline}</p>
                  <p className="mt-1 text-[11.5px] text-muted">{industryLabel(p.industry)}</p>
                </div>
              </div>
              <div className="flex-1 space-y-4 border-t border-line px-5 py-4">
                <div>
                  <p className="mb-2 text-[11.5px] font-medium text-muted">{p.agents.length} agents</p>
                  <div className="space-y-1.5">
                    {p.agents.map((a, i) => (
                      <div key={a.name} className="flex items-center gap-2.5">
                        <AgentGlyph kind={a.kind} category={categoryOf(a.kind)} size="sm" />
                        <span className="min-w-0 flex-1 truncate text-[12.5px] text-ink" title={a.description}>
                          {a.name}
                        </span>
                        {i < p.agents.length - 1 ? <ArrowDown className="hidden size-3 text-line-strong" /> : null}
                      </div>
                    ))}
                  </div>
                </div>
                <div className="flex flex-wrap gap-x-5 gap-y-2 text-[12px] text-ink-2">
                  {p.pipelines.map((w) => (
                    <span key={w.name} className="inline-flex items-center gap-1.5">
                      <Workflow className="size-3.5 text-muted" /> {w.name} <span className="text-muted">· {w.trigger}</span>
                    </span>
                  ))}
                  {p.datasets.map((d) => (
                    <span key={d} className="inline-flex items-center gap-1.5">
                      <Database className="size-3.5 text-muted" /> {d}
                    </span>
                  ))}
                  {p.required_integrations.length ? (
                    <span className="inline-flex items-center gap-1.5">
                      <Plug className="size-3.5 text-muted" /> Needs {p.required_integrations.join(", ")}
                    </span>
                  ) : null}
                </div>
              </div>
              <div className="flex items-center justify-between gap-3 border-t border-line px-5 py-3">
                <span className="text-[11.5px] text-muted">{p.installed ? `Installed ${ago(p.installed.at)}` : "Not installed"}</span>
                <Button
                  variant={p.installed && !p.installed.upgrade_available ? "secondary" : "primary"}
                  icon={<Download className="size-3.5" />}
                  loading={install.isPending && install.variables?.key === p.key}
                  disabledReason={perms.reason("agents.manage")}
                  onClick={() => install.mutate(p)}
                >
                  {p.installed ? (p.installed.upgrade_available ? `Update to v${p.version}` : "Install again") : "Install"}
                </Button>
              </div>
            </div>
          );
        })}
      </div>

      <Dialog
        open={!!result}
        onClose={() => setResult(null)}
        size="sm"
        title={result ? `${result.pkg.name} installed` : ""}
        footer={
          <>
            <Button onClick={() => setResult(null)}>Close</Button>
            <Button variant="primary" onClick={() => router.push("/pipelines")}>
              Open workflows
            </Button>
          </>
        }
      >
        {result ? (
          <div className="space-y-4 text-[13px]">
            <div className="grid grid-cols-3 gap-3 text-center">
              {(["agents", "pipelines", "datasets"] as const).map((k) => (
                <div key={k} className="rounded-xl border border-line bg-surface-2 py-3">
                  <p className="text-[22px] font-semibold text-ink tabular">{result.r.created[k]}</p>
                  <p className="text-[11.5px] text-muted">{k === "pipelines" ? "workflows" : k} created</p>
                </div>
              ))}
            </div>
            {result.r.skipped.length ? (
              <div>
                <p className="mb-1.5 text-[12px] font-medium text-muted">Already existed, left untouched</p>
                <div className="flex flex-wrap gap-1.5">
                  {result.r.skipped.map((s) => (
                    <Badge key={s}>{s}</Badge>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-ink-2">Everything was new. Nothing existing was changed.</p>
            )}
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
