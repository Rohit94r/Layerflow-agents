"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity as ActivityIcon,
  ArrowRight,
  Bot,
  Brain,
  CalendarClock,
  CheckCircle2,
  Circle,
  Database,
  FileText,
  Gauge,
  ImageIcon,
  Map as MapIcon,
  MapPin,
  Play,
  Plug,
  Rocket,
  ScanSearch,
  Search,
  Target,
  ThumbsUp,
  TrendingUp,
  Users,
  Workflow,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { ContentThumb } from "@/components/platform/image-gallery";
import { usePermissions } from "@/components/platform/kit";
import { RoomPreview } from "@/components/room/room-preview";
import { Badge, Button, Card, CardHeader, ErrorState, Skeleton, cn } from "@/components/ui";
import { useActivateTeam, useTeams } from "@/lib/aentazo-api";
import { errorMessage, get, post } from "@/lib/api";
import { ago, dateTime, num } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { ActivityItem, WorkspaceProgress } from "@/lib/platform-ops-types";
import type { CollectedOut, DashboardOut } from "@/lib/dashboard-types";
import { postedLabel } from "@/components/room/blog-posts";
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

function Tile({ label, value, hint, href, icon, tone }: { label: string; value: ReactNode; hint?: ReactNode; href: string; icon: ReactNode; tone?: "ok" | "warn" | "bad" | "accent" }) {
  return (
    <Link href={href} className="group flex min-w-0 flex-col rounded-xl border border-line bg-surface px-4 py-3.5 shadow-sm transition-all hover:-translate-y-px hover:border-line-strong hover:shadow-md">
      <span className="flex items-center justify-between gap-2">
        <span className="truncate text-[12px] font-medium text-muted">{label}</span>
        <span className="text-muted group-hover:text-accent [&_svg]:size-4">{icon}</span>
      </span>
      <span className={cn("mt-1.5 text-[24px] leading-none font-semibold tabular", tone === "ok" ? "text-ok" : tone === "bad" ? "text-bad" : tone === "warn" ? "text-warn" : tone === "accent" ? "text-accent" : "text-ink")}>
        {value}
      </span>
      {hint ? <span className="mt-1.5 truncate text-[11.5px] text-ink-2">{hint}</span> : null}
    </Link>
  );
}

function every(min: number | null): string {
  if (!min) return "";
  if (min % 10080 === 0) return min === 10080 ? "every week" : `every ${min / 10080} weeks`;
  if (min % 1440 === 0) return min === 1440 ? "every day" : `every ${min / 1440} days`;
  if (min % 60 === 0) return min === 60 ? "every hour" : `every ${min / 60} hours`;
  return `every ${min} min`;
}

const LEVEL_DOT: Record<ActivityItem["level"], string> = { info: "bg-info", success: "bg-ok", warn: "bg-warn", error: "bg-bad" };

const FEATURES: { href: string; label: string; hint: string; icon: ReactNode }[] = [
  { href: "/teams/seo", label: "SEO Room", hint: "Audit, keywords, blogs, publishing", icon: <TrendingUp /> },
  { href: "/keyword-map", label: "Keyword map", hint: "Every keyword and its page", icon: <MapIcon /> },
  { href: "/content", label: "Blogs & content", hint: "Read, edit, approve", icon: <FileText /> },
  { href: "/collected", label: "What we collected", hint: "Pictures and scraped pages", icon: <ImageIcon /> },
  { href: "/datasets", label: "Datasets", hint: "Room by room, export / import", icon: <Database /> },
  { href: "/teams/scraper", label: "Web Scraper", hint: "Crawl and watch sites", icon: <ScanSearch /> },
  { href: "/teams/images", label: "Image Room", hint: "Image SEO audit", icon: <ImageIcon /> },
  { href: "/teams/leads", label: "Lead Room", hint: "Find and score leads", icon: <Users /> },
  { href: "/leads", label: "Leads", hint: "Every lead found", icon: <Target /> },
  { href: "/pipelines", label: "Workflows", hint: "Schedules and steps", icon: <Workflow /> },
  { href: "/runs", label: "Runs", hint: "Every run, step by step", icon: <Play /> },
  { href: "/fleet", label: "Fleet (live)", hint: "What is working now", icon: <Gauge /> },
  { href: "/activity", label: "Activity", hint: "Full history", icon: <ActivityIcon /> },
  { href: "/agents", label: "My agents", hint: "Settings per agent", icon: <Bot /> },
  { href: "/brain", label: "Memory & skills", hint: "What the agents learnt", icon: <Brain /> },
  { href: "/connections", label: "Connections", hint: "Website, WordPress, GSC", icon: <Plug /> },
];

export default function HomePage() {
  const ws = useWorkspace();
  const router = useRouter();
  const perms = usePermissions();
  const teams = useTeams();
  const dash = useQuery({ queryKey: ["dashboard", ws.slug], queryFn: () => get<DashboardOut>("/dashboard"), refetchInterval: 20_000 });
  const progress = useQuery({ queryKey: ["progress", ws.slug], queryFn: () => get<WorkspaceProgress>("/progress"), refetchInterval: 30_000 });
  const feed = useQuery({ queryKey: ["activity", "home", ws.slug], queryFn: () => get<{ items: ActivityItem[] }>("/activity", { limit: 14 }), refetchInterval: 15_000 });
  const pics = useQuery({ queryKey: ["collected", "home", ws.slug], queryFn: () => get<CollectedOut>("/collected", { limit: 12 }), refetchInterval: 60_000 });
  const drafts = useQuery({ queryKey: ["content", "home-drafts"], queryFn: () => get<Paged<ContentItem>>("/content", { status: "draft", limit: 3 }), refetchInterval: 15_000 });
  const approve = useAction((c: ContentItem) => post<ContentItem>(`/content/${c.id}/approve`), {
    success: (r) => `Approved “${r.title.slice(0, 48)}${r.title.length > 48 ? "…" : ""}”`,
    invalidate: [["content"], ["progress"], ["activity"], ["notifications"], ["runs"], ["teams"], ["dashboard"]],
  });
  const d = dash.data;
  const t = d?.totals;
  const p = progress.data;
  const first = ws.me?.user.name?.split(" ")[0];
  const steps = p?.next_steps ?? [];
  const stepsLeft = steps.filter((s) => !s.done).length;
  const anyActive = (teams.data ?? []).some((x) => x.activated);

  return (
    <div className="w-full max-w-none space-y-5 pb-8">
      {/* Hello + live status */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="text-[14px] text-muted">
            {greeting()}
            {first ? `, ${first}` : ""}
          </p>
          <h1 className="mt-1 truncate text-[26px] font-semibold tracking-tight text-ink">{d?.brand || ws.name || "Your workspace"}</h1>
          <p className="mt-0.5 text-[13px] text-ink-2">
            {d?.site ? (
              <a href={d.site} target="_blank" rel="noreferrer" className="hover:text-accent hover:underline">
                {d.site.replace(/^https?:\/\//, "")}
              </a>
            ) : (
              <Link href="/onboarding" className="text-accent hover:underline">
                Add your website
              </Link>
            )}
            {d?.site_type ? <span className="text-muted"> · {d.site_type}</span> : null}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {t?.running ? (
            <Link href="/fleet" className="inline-flex items-center gap-1.5 rounded-lg border border-accent/40 bg-accent-soft px-3 py-1.5 text-[13px] font-medium text-accent">
              <span className="size-2 animate-pulse rounded-full bg-accent" /> {t.running} running now
            </Link>
          ) : null}
          {t?.waiting ? (
            <Link href="/runs?status=awaiting_approval" className="inline-flex items-center gap-1.5 rounded-lg border border-warn/40 bg-warn-soft px-3 py-1.5 text-[13px] font-medium text-warn hover:border-warn">
              {t.waiting} waiting for your OK <ArrowRight className="size-3.5" />
            </Link>
          ) : null}
          <Button variant="primary" icon={<TrendingUp className="size-3.5" />} onClick={() => router.push("/teams/seo")}>
            Open SEO Room
          </Button>
        </div>
      </div>

      {!teams.isPending && !anyActive ? <FirstRun canManage={perms.reason("agents.manage")} /> : null}

      {/* SEO at a glance */}
      {dash.isError ? (
        <ErrorState error={dash.error} onRetry={() => dash.refetch()} />
      ) : !d || !t ? (
        <Skeleton className="h-[190px] rounded-2xl" />
      ) : (
        <Card className="overflow-hidden rounded-2xl">
          <div className="grid lg:grid-cols-[minmax(0,1.1fr)_minmax(0,2fr)]">
            <div className="flex flex-col justify-between gap-4 border-b border-line bg-gradient-to-br from-accent-soft/70 to-transparent p-5 lg:border-r lg:border-b-0">
              <div>
                <p className="flex items-center gap-2 text-[12px] font-semibold tracking-wide text-accent uppercase">
                  <TrendingUp className="size-3.5" /> SEO at a glance
                </p>
                <p className="mt-3 text-[13px] text-ink-2">Last blog posted</p>
                <p className="text-[17px] font-semibold text-ink">{d.seo.last_post_at ? dateTime(d.seo.last_post_at, "EEE d MMM yyyy, HH:mm") : "Nothing posted yet"}</p>
                {d.seo.last_post_at ? <p className="text-[12px] text-muted">{ago(d.seo.last_post_at)}</p> : null}
                <p className="mt-3 flex items-center gap-1.5 text-[13px] text-ink-2">
                  <CalendarClock className="size-3.5" /> Next blog
                </p>
                <p className="text-[17px] font-semibold text-ink">{d.seo.next_post_at ? dateTime(d.seo.next_post_at, "EEE d MMM yyyy, HH:mm") : "No schedule on"}</p>
                <p className="text-[12px] text-muted">{d.seo.next_post_at ? `${d.seo.workflow ?? ""} · ${every(d.seo.every_minutes)}` : "Switch on Autopilot in the SEO Room"}</p>
              </div>
              <Link href="/teams/seo" className="inline-flex items-center gap-1 text-[13px] font-medium text-accent hover:underline">
                Go to the SEO Room <ArrowRight className="size-3.5" />
              </Link>
            </div>
            <div className="grid grid-cols-2 gap-3 p-4 sm:grid-cols-3">
              <Tile label="Blogs posted" value={num(t.posted)} hint={`${t.blogs} written · ${t.posted_week} this week`} href="/content?status=published" icon={<FileText />} tone={t.posted ? "ok" : undefined} />
              <Tile label="Blogs with a picture" value={t.blogs ? `${t.blogs_with_image}/${t.blogs}` : "—"} hint={`${num(t.blog_images)} images placed`} href="/collected" icon={<ImageIcon />} />
              <Tile label="Keywords planned" value={num(t.keywords)} hint={`${num(t.planned_pages)} pages planned`} href="/keyword-map" icon={<Search />} tone="accent" />
              <Tile label="City pages" value={num(t.city_pages)} hint="Checked and planned" href="/teams/seo" icon={<MapPin />} />
              <Tile label="Pages audited" value={num(t.audited_pages)} hint={t.audit_issues ? `${num(t.audit_issues)} issues to fix` : "No issues found"} href="/teams/seo" icon={<ScanSearch />} tone={t.audit_issues ? "warn" : undefined} />
              <Tile label="Your site's pictures" value={num(t.site_pictures)} hint="Read from your website" href="/collected" icon={<ImageIcon />} />
            </div>
          </div>
        </Card>
      )}

      {/* Everything at a glance */}
      {t ? (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
          <Tile label="Runs · 7 days" value={num(t.runs_week)} hint={t.success_rate != null ? `${t.success_rate}% succeeded` : "No runs yet"} href="/runs" icon={<Play />} tone={t.failed_week ? "warn" : undefined} />
          <Tile label="Rows collected" value={num(t.rows)} hint={`+${num(t.rows_week)} this week`} href="/datasets" icon={<Database />} />
          <Tile label="Datasets" value={num(t.datasets)} hint="Export or import" href="/datasets" icon={<Database />} />
          <Tile label="Leads" value={num(t.leads)} hint="Lead Room" href="/leads" icon={<Target />} />
          <Tile label="Images found" value={num(t.images_found)} hint="Image Room" href="/teams/images" icon={<ImageIcon />} />
          <Tile label="Rooms on" value={`${t.rooms_active}/${t.rooms}`} hint={`${t.agents} agents`} href="/teams" icon={<Bot />} />
          <Tile label="Workflows" value={num(t.workflows)} hint={`${t.scheduled} on a schedule`} href="/pipelines" icon={<Workflow />} />
          <Tile label="Waiting for OK" value={num(t.waiting)} hint={t.waiting ? "Needs you" : "Nothing waiting"} href="/runs?status=awaiting_approval" icon={<ThumbsUp />} tone={t.waiting ? "warn" : undefined} />
        </div>
      ) : null}

      {/* Latest blogs + live tracking */}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] [&>*]:min-w-0">
        <Card className="rounded-2xl">
          <CardHeader
            title="Latest blogs"
            subtitle="With their picture and the exact time they went live."
            actions={
              <Link href="/teams/seo" className="inline-flex items-center gap-1 text-[12.5px] text-ink-2 hover:text-accent">
                All blogs <ArrowRight className="size-3.5" />
              </Link>
            }
          />
          {!d ? (
            <div className="p-4">
              <Skeleton className="h-48" />
            </div>
          ) : d.recent_posts.length ? (
            <ul className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">
              {d.recent_posts.map((c) => {
                const pl = postedLabel(c.state);
                return (
                  <li key={c.id} className="overflow-hidden rounded-xl border border-line bg-surface">
                    <Link href={c.content_id ? `/content/${c.content_id}` : "/content"} className="block">
                      <ContentThumb src={c.image} alt={c.title} className="h-28 w-full rounded-none" />
                      <div className="p-3">
                        <Badge tone={pl.tone}>{pl.label}</Badge>
                        <p className="mt-1.5 line-clamp-2 text-[13.5px] leading-snug font-semibold text-ink">{c.title}</p>
                        <p className="mt-1 text-[11.5px] text-muted">
                          {c.posted_at ? `Posted ${dateTime(c.posted_at, "d MMM, HH:mm")}` : c.created_at ? `Written ${dateTime(c.created_at, "d MMM, HH:mm")}` : ""}
                        </p>
                      </div>
                    </Link>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="p-5 text-[13px] text-muted">No blog yet. Open the SEO Room and press Run now: the first blog appears here with its picture.</p>
          )}
        </Card>

        <Card className="rounded-2xl">
          <CardHeader
            title="Live tracking"
            subtitle="Every step the agents take, as it happens."
            actions={
              <Link href="/activity" className="inline-flex items-center gap-1 text-[12.5px] text-ink-2 hover:text-accent">
                Full history <ArrowRight className="size-3.5" />
              </Link>
            }
          />
          {!feed.data ? (
            <div className="p-4">
              <Skeleton className="h-64" />
            </div>
          ) : feed.data.items.length ? (
            <ol className="max-h-[420px] divide-y divide-line overflow-y-auto">
              {feed.data.items.map((e) => (
                <li key={e.id}>
                  <Link href={e.link ?? "/activity"} className="flex gap-3 px-4 py-2.5 hover:bg-surface-2/60">
                    <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", LEVEL_DOT[e.level])} aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[13px] leading-snug text-ink">{e.title}</span>
                      <span className="block truncate text-[11.5px] text-muted">
                        {e.actor ? `${e.actor} · ` : ""}
                        {dateTime(e.at, "d MMM, HH:mm")} · {ago(e.at)}
                      </span>
                    </span>
                  </Link>
                </li>
              ))}
            </ol>
          ) : (
            <p className="p-5 text-[13px] text-muted">Nothing has happened yet. Runs, posts and data saves show up here live.</p>
          )}
        </Card>
      </div>

      {/* Pictures */}
      {pics.data?.pictures.length ? (
        <Card className="rounded-2xl">
          <CardHeader
            title="Pictures the agents found and used"
            subtitle="From your website, placed in blogs, or scraped."
            actions={
              <Link href="/collected" className="inline-flex items-center gap-1 text-[12.5px] text-ink-2 hover:text-accent">
                See everything collected <ArrowRight className="size-3.5" />
              </Link>
            }
          />
          <div className="grid grid-cols-3 gap-2 p-4 sm:grid-cols-4 lg:grid-cols-6">
            {pics.data.pictures.slice(0, 12).map((im) => (
              <Link key={im.url} href="/collected" className="group relative block aspect-[4/3] overflow-hidden rounded-lg border border-line bg-surface-2" title={im.label}>
                {/* eslint-disable-next-line @next/next/no-img-element -- pictures come from any host */}
                <img src={im.url} alt={im.label} loading="lazy" className="size-full object-cover transition-transform group-hover:scale-[1.03]" />
                <span className="absolute bottom-1 left-1 rounded bg-black/60 px-1.5 py-[1px] text-[10px] text-white">{im.source}</span>
              </Link>
            ))}
          </div>
        </Card>
      ) : null}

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

      {/* Rooms */}
      <section>
        <SectionTitle
          hint="Each room is a team of agents. Open one to watch its agents work, step by step."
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
          <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 xl:grid-cols-3">
            {teams.data.map((x) => (
              <RoomPreview key={x.key} team={x} />
            ))}
          </div>
        )}
      </section>

      {/* Every feature */}
      <section>
        <SectionTitle hint="Everything LayerFlow can do, one click away.">All features</SectionTitle>
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-8">
          {FEATURES.map((f) => (
            <Link key={f.href} href={f.href} className="group flex flex-col gap-1.5 rounded-xl border border-line bg-surface p-3 shadow-sm transition-all hover:-translate-y-px hover:border-line-strong">
              <span className="flex size-8 items-center justify-center rounded-lg bg-accent-soft text-accent [&_svg]:size-4">{f.icon}</span>
              <span className="text-[13px] font-semibold text-ink group-hover:text-accent">{f.label}</span>
              <span className="text-[11.5px] leading-snug text-muted">{f.hint}</span>
            </Link>
          ))}
        </div>
      </section>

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
