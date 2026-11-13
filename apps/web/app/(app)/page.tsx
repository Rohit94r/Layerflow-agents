"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bot, CheckCircle2, Circle, FileText, Plug, Play, Workflow } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { RunsChart } from "@/components/platform/charts";
import { Kpi, StatusPill } from "@/components/platform/kit";
import { Button, Card, ErrorState, Skeleton, cn } from "@/components/ui";
import { get } from "@/lib/api";
import { ago, ms, num } from "@/lib/format";
import type { Agent, Connection, Pipeline, WorkspaceDashboard } from "@/lib/platform-types";
import { industryLabel, useWorkspace } from "@/lib/workspace";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function Onboarding() {
  const conns = useQuery({ queryKey: ["connections"], queryFn: () => get<{ items: Connection[] }>("/connections") });
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => get<{ items: Agent[] }>("/agents") });
  const pipes = useQuery({ queryKey: ["pipelines"], queryFn: () => get<{ items: Pipeline[] }>("/pipelines") });
  if (!conns.data || !agents.data || !pipes.data) return null;
  const steps = [
    { done: conns.data.items.length > 0, title: "Connect your website", body: "Next.js, WordPress, a webhook or any REST site.", href: "/connections", icon: Plug },
    { done: agents.data.items.length > 0, title: "Activate agents", body: "Pick ready-made agents from the catalogue.", href: "/catalogue", icon: Bot },
    { done: pipes.data.items.length > 0, title: "Create a workflow", body: "Chain agents: collect → clean → write → publish.", href: "/pipelines/new", icon: Workflow },
    { done: pipes.data.items.some((p) => p.last_run), title: "Run it", body: "Watch every step live, then approve the output.", href: "/pipelines", icon: Play },
  ];
  const done = steps.filter((s) => s.done).length;
  if (done === steps.length) return null;
  const next = steps.find((s) => !s.done);
  return (
    <Card className="mb-8 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <p className="text-[15px] font-semibold text-ink">Get set up</p>
          <p className="text-[13px] text-ink-2">
            {done} of {steps.length} done · about 5 minutes
          </p>
        </div>
        <div className="h-1.5 w-40 overflow-hidden rounded-full bg-surface-3">
          <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${(done / steps.length) * 100}%` }} />
        </div>
      </div>
      <div className="grid sm:grid-cols-2 lg:grid-cols-4">
        {steps.map((s, i) => (
          <Link key={s.title} href={s.href} className={cn("group flex gap-3 border-line p-5 transition-colors hover:bg-surface-2/60", i > 0 && "border-t sm:border-t-0 sm:border-l", s === next && "bg-accent-soft/40")}>
            {s.done ? <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-ok" /> : <Circle className={cn("mt-0.5 size-5 shrink-0", s === next ? "text-accent" : "text-line-strong")} />}
            <span>
              <span className={cn("block text-[13.5px] font-medium", s.done ? "text-muted line-through" : "text-ink")}>{s.title}</span>
              <span className="mt-0.5 block text-[12.5px] text-muted">{s.body}</span>
              {s === next ? (
                <span className="mt-2 inline-flex items-center gap-1 text-[12.5px] font-medium text-accent">
                  Start <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
                </span>
              ) : null}
            </span>
          </Link>
        ))}
      </div>
    </Card>
  );
}

function Panel({ title, action, children, className }: { title: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <Card className={cn("flex flex-col", className)}>
      <div className="flex items-center justify-between gap-2 px-5 pt-4 pb-2">
        <h2 className="text-[13.5px] font-semibold text-ink">{title}</h2>
        {action}
      </div>
      <div className="min-h-0 flex-1 px-5 pb-4">{children}</div>
    </Card>
  );
}

const linkCls = "inline-flex items-center gap-1 text-[12.5px] font-medium text-ink-2 hover:text-accent";

export default function HomePage() {
  const ws = useWorkspace();
  const router = useRouter();
  const q = useQuery({ queryKey: ["workspace-dashboard", ws.slug], queryFn: () => get<WorkspaceDashboard>("/dashboard/workspace"), refetchInterval: 10_000 });
  const d = q.data;
  const first = ws.me?.user.name?.split(" ")[0];

  return (
    <div className="mx-auto max-w-[1200px]">
      <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[13px] text-muted">
            {greeting()}
            {first ? `, ${first}` : ""}
          </p>
          <h1 className="mt-0.5 text-[26px] font-semibold tracking-tight text-ink">{ws.name}</h1>
          {d ? (
            <p className="mt-1 text-[13px] text-ink-2">
              {industryLabel(d.workspace.industry)}
              {d.workspace.domain ? ` · ${d.workspace.domain}` : ""} · {d.workspace.stats.agents} agent{d.workspace.stats.agents === 1 ? "" : "s"} · {d.workspace.stats.pipelines} workflow{d.workspace.stats.pipelines === 1 ? "" : "s"}
            </p>
          ) : null}
        </div>
        {d && d.pending_approval > 0 ? (
          <Button variant="primary" size="lg" onClick={() => router.push("/content?status=draft")} icon={<FileText className="size-4" />}>
            Review {d.pending_approval} approval{d.pending_approval === 1 ? "" : "s"}
          </Button>
        ) : (
          <Button variant="primary" size="lg" onClick={() => router.push("/pipelines")} icon={<Play className="size-4" />}>
            Run a workflow
          </Button>
        )}
      </div>

      <Onboarding />

      {q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : null}
      {q.isPending ? (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-[92px] rounded-xl" />
            ))}
          </div>
          <Skeleton className="h-72 rounded-xl" />
        </div>
      ) : null}

      {d ? (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Kpi label="Runs · 24h" value={num(d.workspace.stats.runs_24h)} hint={d.workspace.stats.failed_24h ? `${d.workspace.stats.failed_24h} failed` : "No failures"} tone={d.workspace.stats.failed_24h ? undefined : undefined} />
            <Kpi label="Needs approval" value={num(d.pending_approval)} hint="Drafts waiting for you" tone={d.pending_approval ? "warn" : undefined} />
            <Kpi label="Content · 7d" value={num(d.workspace.stats.content_7d)} hint={`${d.workspace.stats.published_7d} published`} />
            <Kpi label={ws.has("datasets") ? "Dataset records" : "Published · 7d"} value={num(ws.has("datasets") ? d.workspace.stats.records : d.workspace.stats.published_7d)} hint={ws.has("datasets") ? "Across all datasets" : "To your connections"} />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3 [&>*]:min-w-0">
            <div className="space-y-6 lg:col-span-2">
              <Panel
                title="Runs · last 14 days"
                action={
                  <Link href="/runs" className={linkCls}>
                    All runs <ArrowRight className="size-3.5" />
                  </Link>
                }
              >
                <RunsChart data={d.runs_by_day} />
              </Panel>
              <Panel title="Recent runs">
                {d.recent_runs.length ? (
                  <ul className="-mx-2">
                    {d.recent_runs.slice(0, 6).map((r) => (
                      <li key={r.id}>
                        <Link href={`/runs/${r.id}`} className="flex items-center gap-3 rounded-lg px-2 py-2.5 hover:bg-surface-2">
                          <StatusPill status={r.status} />
                          <span className="min-w-0 flex-1 truncate text-[13px] text-ink">{r.pipeline_name}</span>
                          <span className="hidden text-xs text-muted sm:inline">
                            {r.items_out} {r.items_out === 1 ? "item" : "items"}{r.content_created ? ` · ${r.content_created} content` : ""}
                          </span>
                          <span className="w-16 text-right text-xs text-muted tabular">{r.duration_ms ? ms(r.duration_ms) : "—"}</span>
                          <span className="w-24 text-right text-xs whitespace-nowrap text-muted">{ago(r.created_at)}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="py-6 text-center text-[13px] text-muted">No runs yet. Run a workflow to see it here.</p>
                )}
              </Panel>
            </div>

            <div className="space-y-6">
              <Panel
                title="Recent content"
                action={
                  <Link href="/content" className={linkCls}>
                    All <ArrowRight className="size-3.5" />
                  </Link>
                }
              >
                {d.recent_content.length ? (
                  <ul className="-mx-2">
                    {d.recent_content.slice(0, 5).map((c) => (
                      <li key={c.id}>
                        <Link href={`/content/${c.id}`} className="block rounded-lg px-2 py-2.5 hover:bg-surface-2">
                          <span className="line-clamp-2 text-[13px] leading-snug text-ink">{c.title}</span>
                          <span className="mt-1 flex items-center gap-2 text-[11.5px] text-muted">
                            <StatusPill status={c.status} className="px-1.5 py-[2px] text-[10.5px]" />
                            {c.variants.length} formats · {ago(c.created_at)}
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="py-6 text-center text-[13px] text-muted">Nothing created yet.</p>
                )}
              </Panel>
              <Panel title="Activity">
                {d.activity.length ? (
                  <ul className="space-y-3">
                    {d.activity.slice(0, 6).map((a) => (
                      <li key={a.id} className="flex gap-2.5">
                        <span className={cn("mt-1.5 size-1.5 shrink-0 rounded-full", a.status === "error" ? "bg-bad" : a.status === "warn" ? "bg-warn" : a.status === "ok" ? "bg-ok" : "bg-muted")} />
                        <span className="min-w-0">
                          <span className="block text-[12.5px] leading-snug text-ink-2">{a.message}</span>
                          <span className="text-[11px] text-muted">{ago(a.at)}</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="py-6 text-center text-[13px] text-muted">Quiet so far.</p>
                )}
              </Panel>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
