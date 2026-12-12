"use client";

// "Your blog posts": the simplest possible view for a non-technical client. Every article the room wrote, with its
// picture, and one plain answer: Posted on your website, or Not posted (and why). "Read the blog" opens the full article
// exactly as written (headings, images, captions). Real rows only (GET /teams/{key}/changes + GET /content/{id}).

import { useQuery } from "@tanstack/react-query";
import { BookOpen, CheckCircle2, CircleAlert, Clock, ExternalLink, ImageOff } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { FilterChips, Markdown } from "@/components/platform/kit";
import { Badge, Button, Card, CardHeader, Drawer, Skeleton } from "@/components/ui";
import { useTeamChanges } from "@/lib/aentazo-api";
import type { ChangeState, SiteChange } from "@/lib/aentazo-types";
import { get } from "@/lib/api";
import { ago, dateTime } from "@/lib/format";
import type { ContentItem } from "@/lib/platform-types";

const POSTED: ChangeState[] = ["published", "verified", "live_mismatch"];
const WAITING: ChangeState[] = ["awaiting_approval", "approved", "manual", "draft"];

type View = "all" | "posted" | "not_posted";

export function postedLabel(state: ChangeState): { label: string; tone: "ok" | "warn" | "info" | "neutral"; posted: boolean } {
  if (state === "verified") return { label: "Posted · checked live", tone: "ok", posted: true };
  if (POSTED.includes(state)) return { label: "Posted on your website", tone: "ok", posted: true };
  if (WAITING.includes(state)) return { label: "Not posted yet", tone: "info", posted: false };
  return { label: "Not posted", tone: "warn", posted: false };
}

function PostCard({ c, onRead }: { c: SiteChange; onRead: () => void }) {
  const p = postedLabel(c.state);
  return (
    <li className="flex flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-sm">
      <button type="button" onClick={onRead} className="block aspect-[16/9] w-full overflow-hidden bg-surface-2" aria-label={`Read ${c.title}`}>
        {c.image ? (
          // eslint-disable-next-line @next/next/no-img-element -- article images come from any host
          <img src={c.image} alt="" loading="lazy" className="size-full object-cover transition-transform hover:scale-[1.02]" />
        ) : (
          <span className="flex size-full items-center justify-center text-muted">
            <ImageOff className="size-6" aria-hidden />
          </span>
        )}
      </button>
      <div className="flex flex-1 flex-col gap-2 p-3.5">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={p.tone}>
            {p.posted ? <CheckCircle2 className="size-3.5" aria-hidden /> : p.tone === "info" ? <Clock className="size-3.5" aria-hidden /> : <CircleAlert className="size-3.5" aria-hidden />}
            {p.label}
          </Badge>
        </div>
        <p className="text-[12px] text-muted">
          {c.posted_at ? (
            <>
              <span className="font-medium text-ink-2">Posted {dateTime(c.posted_at, "d MMM yyyy, HH:mm")}</span> · {ago(c.posted_at)}
            </>
          ) : c.created_at ? (
            <>Written {dateTime(c.created_at, "d MMM yyyy, HH:mm")} · not posted yet</>
          ) : null}
        </p>
        <button type="button" onClick={onRead} className="text-left text-[14.5px] leading-snug font-semibold text-ink hover:underline">
          {c.title}
        </button>
        {c.summary ? <p className="line-clamp-2 text-[12.5px] text-ink-2">{c.summary}</p> : null}
        {!p.posted && c.reason ? <p className="text-[12.5px] text-warn">{c.reason}</p> : null}
        <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
          <Button size="xs" variant="secondary" icon={<BookOpen className="size-3" />} onClick={onRead}>
            Read the blog
          </Button>
          {p.posted && c.url ? (
            <a href={c.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[12.5px] font-medium text-accent hover:underline">
              See it on your website <ExternalLink className="size-3" aria-hidden />
            </a>
          ) : null}
        </div>
      </div>
    </li>
  );
}

function ArticleReader({ change, onClose }: { change: SiteChange; onClose: () => void }) {
  const q = useQuery({ queryKey: ["content", change.content_id], queryFn: () => get<ContentItem>(`/content/${change.content_id}`), enabled: !!change.content_id });
  const item = q.data;
  const p = postedLabel(change.state);
  const variant = item ? (item.variants.find((v) => v.format === "article") ?? item.variants.find((v) => v.format === "blog_post") ?? item.variants[0]) : undefined;
  const body = variant?.body ?? "";
  const cover = item?.image_url ?? change.image ?? null;
  const extra = (item?.images ?? []).filter((im) => im.url !== cover && !body.includes(im.url));
  return (
    <Drawer open onClose={onClose} title={change.title} width="w-[760px]"
      footer={
        <>
          {change.content_id ? (
            <Link href={`/content/${change.content_id}`}>
              <Button variant="ghost">Edit this article</Button>
            </Link>
          ) : null}
          {p.posted && change.url ? (
            <a href={change.url} target="_blank" rel="noreferrer">
              <Button variant="primary" icon={<ExternalLink className="size-3.5" />}>
                See it on your website
              </Button>
            </a>
          ) : null}
        </>
      }
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={p.tone}>{p.label}</Badge>
          {change.posted_at || item?.published_at ? (
            <span className="text-[12px] text-muted">Posted {dateTime(change.posted_at ?? item?.published_at, "EEEE d MMM yyyy, HH:mm")}</span>
          ) : change.created_at ? (
            <span className="text-[12px] text-muted">Written {dateTime(change.created_at, "d MMM yyyy, HH:mm")}</span>
          ) : null}
        </div>
        {change.detail.destinations?.length ? (
          <ul className="space-y-1 rounded-lg border border-line px-3 py-2 text-[12.5px]">
            {change.detail.destinations.map((d, i) => (
              <li key={i} className="flex flex-wrap items-center gap-x-2">
                <span className="font-medium text-ink">{d.name ?? "Website"}</span>
                <span className={d.status === "published" ? "text-ok" : d.status === "failed" ? "text-bad" : "text-muted"}>{d.status ?? "—"}</span>
                {d.at ? <span className="text-muted">{dateTime(d.at, "d MMM yyyy, HH:mm")}</span> : null}
                {d.url ? (
                  <a href={d.url} target="_blank" rel="noreferrer" className="truncate text-accent hover:underline">
                    {d.url}
                  </a>
                ) : null}
                {d.error ? <span className="text-bad">{d.error}</span> : null}
              </li>
            ))}
          </ul>
        ) : null}
        {!p.posted && change.reason ? <p className="rounded-lg bg-surface-2 px-3 py-2 text-[13px] text-ink-2">{change.reason}</p> : null}
        {q.isPending ? (
          <Skeleton className="h-96" />
        ) : !item ? (
          <p className="text-[13px] text-muted">This article could not be loaded.</p>
        ) : (
          <>
            {cover && !body.includes(cover) ? (
              // eslint-disable-next-line @next/next/no-img-element -- article images come from any host
              <img src={cover} alt="" className="max-h-[380px] w-full rounded-xl border border-line object-cover" />
            ) : null}
            {item.seo?.meta_description ? (
              <p className="text-[12.5px] text-muted">
                <span className="font-medium text-ink-2">Google shows:</span> {item.seo.meta_description}
              </p>
            ) : null}
            <article className="rounded-xl border border-line bg-surface px-5 py-4">
              <Markdown text={body.trim().startsWith("#") ? body : `# ${item.title}\n\n${body}`} serif />
            </article>
            {extra.length ? (
              <div>
                <p className="mb-2 text-[12.5px] font-medium text-ink-2">More images for this article</p>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {extra.map((im) => (
                    <figure key={im.url}>
                      {/* eslint-disable-next-line @next/next/no-img-element -- article images come from any host */}
                      <img src={im.thumb_url ?? im.url} alt={im.alt ?? ""} className="aspect-[4/3] w-full rounded-lg border border-line object-cover" />
                      {im.credit || im.license ? <figcaption className="mt-1 text-[11px] text-muted">{[im.credit, im.license].filter(Boolean).join(" · ")}</figcaption> : null}
                    </figure>
                  ))}
                </div>
              </div>
            ) : null}
          </>
        )}
      </div>
    </Drawer>
  );
}

function everyText(min: number): string {
  if (min % 10080 === 0) return min === 10080 ? "week" : `${min / 10080} weeks`;
  if (min % 1440 === 0) return min === 1440 ? "day" : `${min / 1440} days`;
  if (min % 60 === 0) return min === 60 ? "hour" : `${min / 60} hours`;
  return `${min} minutes`;
}

export function BlogPosts({ teamKey }: { teamKey: string }) {
  const q = useTeamChanges(teamKey);
  const [view, setView] = useState<View>("all");
  const [reading, setReading] = useState<SiteChange | null>(null);
  const posts = useMemo(() => (q.data?.items ?? []).filter((c) => c.kind === "article"), [q.data]);
  const posted = posts.filter((c) => postedLabel(c.state).posted);
  const shown = view === "all" ? posts : view === "posted" ? posted : posts.filter((c) => !postedLabel(c.state).posted);
  const lastPosted = posted.map((c) => c.posted_at).filter(Boolean).sort().at(-1) ?? null;
  const next = q.data?.schedule?.next_post_at ?? null;
  return (
    <Card>
      <CardHeader
        title="Your blog posts"
        subtitle={
          posts.length
            ? `${posted.length} posted on your website · ${posts.length - posted.length} not posted. Click any post to read it in full.`
            : "Every blog this room writes appears here with its picture, and whether it is on your website."
        }
      />
      <div className="flex flex-wrap gap-x-6 gap-y-1 border-b border-line px-4 pb-3 text-[12.5px]">
        <span className="text-muted">
          Last post:{" "}
          <span className="font-medium text-ink">{lastPosted ? `${dateTime(lastPosted, "d MMM yyyy, HH:mm")} (${ago(lastPosted)})` : "none yet"}</span>
        </span>
        <span className="text-muted">
          Next post:{" "}
          <span className="font-medium text-ink">
            {next ? `${dateTime(next, "EEE d MMM yyyy, HH:mm")}` : "no schedule on (switch on Autopilot)"}
          </span>
          {next && q.data?.schedule?.every_minutes ? <span> · every {everyText(q.data.schedule.every_minutes)}</span> : null}
        </span>
      </div>
      {posts.length ? (
        <div className="border-b border-line px-4 py-3">
          <FilterChips
            value={view}
            onChange={setView}
            options={[
              { value: "all", label: "All", count: posts.length },
              { value: "posted", label: "Posted", count: posted.length },
              { value: "not_posted", label: "Not posted", count: posts.length - posted.length },
            ]}
          />
        </div>
      ) : null}
      {q.isPending ? (
        <div className="p-4">
          <Skeleton className="h-48" />
        </div>
      ) : shown.length ? (
        <ul className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">
          {shown.slice(0, 60).map((c) => (
            <PostCard key={c.id} c={c} onRead={() => setReading(c)} />
          ))}
        </ul>
      ) : (
        <p className="p-5 text-[13px] text-muted">
          {posts.length ? "Nothing here." : "No blog yet. Press “Run now” on SEO Autopilot (or switch on Autopilot) and the first post appears here."}
        </p>
      )}
      {reading ? <ArticleReader change={reading} onClose={() => setReading(null)} /> : null}
    </Card>
  );
}
