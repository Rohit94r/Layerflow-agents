"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Circle, Rocket, ThumbsUp, TrendingUp } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { ContentThumb } from "@/components/platform/image-gallery";
import { usePermissions } from "@/components/platform/kit";
import { RoomPreview } from "@/components/room/room-preview";
import { Button, Card, ErrorState, Skeleton, Stat, cn } from "@/components/ui";
import { useActivateTeam, useTeams } from "@/lib/aentazo-api";
import { errorMessage, get, post } from "@/lib/api";
import { ago, num } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { WorkspaceProgress } from "@/lib/platform-ops-types";
import type { ContentItem, Paged } from "@/lib/platform-types";
import { useWorkspace } from "@/lib/workspace";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function SectionTitle({ children, action, hint }: { children: ReactNode; action?: ReactNode; hint?: ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="text-[17px] font-semibold tracking-tight text-ink">{children}</h2>
        {hint ? <p className="mt-0.5 text-[13px] text-ink-2">{hint}</p> : null}
      </div>
      {action}
    </div>
  );
}

/** Shown until the workspace has at least one room switched on. Two honest next steps, nothing pre-filled. */
function FirstRun({ canManage }: { canManage: string | null }) {
  const activate = useActivateTeam("seo");
  const router = useRouter();
  return (
    <Card className="overflow-hidden rounded-2xl">
      <div className="grid md:grid-cols-2">
        <div className="border-b border-line p-4 md:border-r md:border-b-0">
          <span className="flex size-10 items-center justify-center rounded-xl bg-accent-soft text-accent">
            <Rocket className="size-5" />
          </span>
          <p className="mt-4 text-[15px] font-semibold text-ink">Onboard your website</p>
          <p className="mt-1 text-[13px] leading-relaxed text-ink-2">
            The onboarding agent reads your site and proposes cities, courses, keyword templates and sources from what it actually finds.
            You review every value before anything is switched on.
          </p>
          <Button variant="primary" className="mt-4" icon={<ArrowRight className="size-3.5" />} onClick={() => router.push("/onboarding")}>
            Start onboarding
          </Button>
        </div>
        <div className="p-4">
          <span className="flex size-10 items-center justify-center rounded-xl bg-surface-2 text-ink-2">
            <TrendingUp className="size-5" />
          </span>
          <p className="mt-4 text-[15px] font-semibold text-ink">Activate the SEO room</p>
          <p className="mt-1 text-[13px] leading-relaxed text-ink-2">
            Installs the SEO team (audit, keyword map, writer, images, metadata, publishing with approval, live verification) with
            empty datasets. Configure it afterwards in each agent&apos;s settings.
          </p>
          <Button
            className="mt-4"
            loading={activate.isPending}
            disabledReason={canManage}
            onClick={() => activate.mutate(undefined, { onSuccess: () => router.push("/teams/seo") })}
          >
            Activate SEO room
          </Button>
          {activate.isError ? (
            <p role="alert" className="mt-3 rounded-md bg-bad-soft px-3 py-2 text-[12.5px] text-bad">
              {errorMessage(activate.error)}
            </p>
          ) : null}
        </div>
      </div>
    </Card>
  );
}

export default function HomePage() {
  const ws = useWorkspace();
  const router = useRouter();
  const perms = usePermissions();
  const teams = useTeams();
  const progress = useQuery({ queryKey: ["progress", ws.slug], queryFn: () => get<WorkspaceProgress>("/progress"), refetchInterval: 15_000 });
  const drafts = useQuery({ queryKey: ["content", "home-drafts"], queryFn: () => get<Paged<ContentItem>>("/content", { status: "draft", limit: 3 }), refetchInterval: 15_000 });
  const approve = useAction((c: ContentItem) => post<ContentItem>(`/content/${c.id}/approve`), {
    success: (r) => `Approved “${r.title.slice(0, 48)}${r.title.length > 48 ? "…" : ""}”`,
    invalidate: [["content"], ["progress"], ["activity"], ["notifications"], ["runs"], ["teams"]],
  });
  const p = progress.data;
  const first = ws.me?.user.name?.split(" ")[0];
  const steps = p?.next_steps ?? [];
  const stepsLeft = steps.filter((s) => !s.done).length;
  const anyActive = (teams.data ?? []).some((t) => t.activated);
  const waiting = (teams.data ?? []).reduce((n, t) => n + t.live.awaiting_approval, 0);
  const running = (teams.data ?? []).reduce((n, t) => n + t.live.running, 0);

  return (
    <div className="w-full max-w-none space-y-4 pb-6">
      {/* Hello */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[14px] text-muted">
            {greeting()}
            {first ? `, ${first}` : ""}
          </p>
          <h1 className="mt-1 text-[28px] font-semibold tracking-tight text-ink">
            {running ? `${running} run${running === 1 ? "" : "s"} in progress` : waiting ? "Some work is waiting for your approval" : "Your agent rooms"}
          </h1>
        </div>
        {waiting ? (
          <Link href="/runs?status=awaiting_approval" className="inline-flex items-center gap-1.5 rounded-lg border border-warn/40 bg-warn-soft px-3 py-1.5 text-[13px] font-medium text-warn hover:border-warn">
            {waiting} waiting for approval <ArrowRight className="size-3.5" />
          </Link>
        ) : null}
      </div>

      {/* Rooms */}
      <section>
        <SectionTitle
          hint="Each room is a team of agents. Open one to watch its agents work, step by step, from the real run log."
          action={
            <Link href="/teams" className="inline-flex items-center gap-1 text-[13px] text-ink-2 hover:text-accent">
              All rooms <ArrowRight className="size-3.5" />
            </Link>
          }
        >
          Rooms
        </SectionTitle>
        {teams.isPending ? (
          <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 xl:grid-cols-3">
            <Skeleton className="h-[220px] rounded-2xl" />
            <Skeleton className="h-[220px] rounded-2xl" />
            <Skeleton className="h-[220px] rounded-2xl" />
          </div>
        ) : teams.isError ? (
          <ErrorState error={teams.error} onRetry={() => teams.refetch()} />
        ) : (
          <div className="space-y-3.5">
            {!anyActive ? <FirstRun canManage={perms.reason("agents.manage")} /> : null}
            <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 xl:grid-cols-3">
              {teams.data.map((t) => (
                <RoomPreview key={t.key} team={t} />
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Today (real counters only) */}
      <section>
        <SectionTitle
          action={
            <Link href="/activity" className="inline-flex items-center gap-1 text-[13px] text-ink-2 hover:text-accent">
              Activity <ArrowRight className="size-3.5" />
            </Link>
          }
        >
          Today
        </SectionTitle>
        {progress.isError ? (
          <ErrorState error={progress.error} onRetry={() => progress.refetch()} />
        ) : !p ? (
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-[92px] rounded-xl" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Runs" value={num(p.today.runs)} href="/runs" />
            <Stat label="Items processed" value={num(p.today.items)} href="/activity" />
            <Stat label="Content written" value={num(p.today.content)} href="/content" />
            <Stat label="Published" value={num(p.today.published)} tone={p.today.published ? "ok" : undefined} href="/content?status=published" />
          </div>
        )}
      </section>

      {/* Needs your OK */}
      {drafts.data?.items.length ? (
        <section>
          <SectionTitle
            action={
              <Link href="/content?status=draft" className="inline-flex items-center gap-1 text-[13px] text-ink-2 hover:text-accent">
                All {drafts.data.total} <ArrowRight className="size-3.5" />
              </Link>
            }
          >
            Needs your OK
          </SectionTitle>
          <div className="grid gap-4 md:grid-cols-3">
            {drafts.data.items.map((c) => (
              <Card key={c.id} className="flex flex-col overflow-hidden rounded-2xl">
                <ContentThumb src={c.image_url ?? c.images?.[0]?.thumb_url ?? c.images?.[0]?.url} alt={c.title} className="h-32 w-full rounded-none" />
                <div className="flex flex-1 flex-col p-4">
                  <p className="line-clamp-2 text-[14px] leading-snug font-semibold text-ink">{c.title}</p>
                  <p className="mt-1 line-clamp-2 flex-1 text-[12.5px] text-ink-2">{c.summary}</p>
                  <p className="mt-2 text-[11.5px] text-muted">
                    {c.variants.length} formats · ready {ago(c.created_at)}
                  </p>
                  <div className="mt-3 flex gap-2">
                    <Button variant="primary" size="lg" className="flex-1" icon={<ThumbsUp className="size-4" />} loading={approve.isPending && approve.variables?.id === c.id} disabledReason={perms.reason("content.approve")} onClick={() => approve.mutate(c)}>
                      Approve
                    </Button>
                    <Button size="lg" onClick={() => router.push(`/content/${c.id}`)}>
                      Look first
                    </Button>
                  </div>
                </div>
              </Card>
            ))}
          </div>
        </section>
      ) : null}

      {/* Getting started */}
      {p && stepsLeft > 0 ? (
        <section>
          <SectionTitle action={<span className="text-[13px] text-muted">{steps.length - stepsLeft} of {steps.length} done</span>}>Getting started</SectionTitle>
          <Card className="divide-y divide-line rounded-2xl">
            {steps.map((s) => (
              <Link key={s.key} href={s.href} className="group flex items-center gap-4 px-5 py-4 transition-colors hover:bg-surface-2/60">
                {s.done ? <CheckCircle2 className="size-5 shrink-0 text-ok" /> : <Circle className="size-5 shrink-0 text-line-strong group-hover:text-accent" />}
                <span className="min-w-0 flex-1">
                  <span className={cn("block text-[14px] font-medium", s.done ? "text-muted line-through" : "text-ink")}>{s.title}</span>
                  <span className="block text-[12.5px] text-muted">{s.description}</span>
                </span>
                {!s.done ? <ArrowRight className="size-4 text-muted group-hover:text-accent" /> : null}
              </Link>
            ))}
          </Card>
        </section>
      ) : null}
    </div>
  );
}
