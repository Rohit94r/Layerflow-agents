"use client";

// Onboarding: the Client Onboarding agent reads the provider's website and proposes a configuration from what it
// actually found (every value lists the page it came from). The client edits the proposal, picks the rooms, and
// applying it activates those rooms with that configuration. Nothing is pre-filled or invented.
import { ArrowRight, Check, ExternalLink, Globe, Plus, Rocket, X } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent, type KeyboardEvent } from "react";
import { usePermissions } from "@/components/platform/kit";
import { Badge, Banner, Button, Card, CardHeader, Input, PageHeader, Spinner, cn, td, th } from "@/components/ui";
import { useOnboardingApply, useOnboardingDiscover } from "@/lib/aentazo-api";
import type { BusinessProfile, InstallReport, OnboardingProposal } from "@/lib/aentazo-types";
import { errorMessage } from "@/lib/api";
import { titleCase } from "@/lib/format";

const ROOMS = [
  { key: "seo", name: "SEO Room", blurb: "Audit, keyword map per city, evidence-backed blogs, images, metadata, publish after approval, live checks." },
  { key: "leads", name: "Lead Room", blurb: "Score every enquiry with fixed rules, route by city, push to your CRM after approval." },
] as const;

function normaliseUrl(raw: string): string {
  const v = raw.trim();
  if (!v) return "";
  return /^https?:\/\//i.test(v) ? v : `https://${v}`;
}

/** Editable list of values: remove with ×, add with Enter. */
function ChipEditor({ label, hint, values, onChange, placeholder }: { label: string; hint?: string; values: string[]; onChange: (v: string[]) => void; placeholder: string }) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const v = draft.trim();
    if (v && !values.includes(v)) onChange([...values, v]);
    setDraft("");
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      add();
    }
  };
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <p className="text-xs font-medium text-ink-2">{label}</p>
        <span className="text-[11.5px] text-muted tabular">{values.length}</span>
      </div>
      <div className="flex min-h-10 flex-wrap items-center gap-1.5 rounded-lg border border-line-strong bg-surface p-1.5">
        {values.map((v) => (
          <span key={v} className="chip" data-active="true">
            {v}
            <button type="button" onClick={() => onChange(values.filter((x) => x !== v))} className="rounded-full text-current opacity-70 hover:opacity-100" aria-label={`Remove ${v}`}>
              <X className="size-3" />
            </button>
          </span>
        ))}
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKey}
          onBlur={add}
          placeholder={placeholder}
          aria-label={`Add to ${label}`}
          className="h-7 min-w-[140px] flex-1 bg-transparent px-1.5 text-[13px] text-ink placeholder:text-muted focus:outline-none"
        />
      </div>
      {hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div className="min-w-0">
      <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">{label}</p>
      <p className={cn("mt-0.5 text-[13px]", value ? "text-ink" : "text-muted")}>{value || "not found"}</p>
    </div>
  );
}

function Reports({ reports }: { reports: InstallReport[] }) {
  return (
    <Card className="p-4">
      <div className="flex items-center gap-2">
        <span className="flex size-7 items-center justify-center rounded-full bg-ok text-white">
          <Check className="size-4" strokeWidth={2.6} />
        </span>
        <p className="text-[15px] font-semibold text-ink">Rooms activated</p>
      </div>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        {reports.map((r) => {
          const room = ROOMS.find((x) => x.key === r.team);
          return (
            <div key={r.team} className="rounded-xl border border-line p-4">
              <p className="text-[14px] font-semibold text-ink">{room?.name ?? titleCase(r.team)}</p>
              <p className="mt-1 text-[12.5px] text-ink-2">
                {r.agents.filter((a) => a.created).length} agent{r.agents.filter((a) => a.created).length === 1 ? "" : "s"} added ·{" "}
                {r.pipelines.filter((p) => p.created).length} workflow{r.pipelines.filter((p) => p.created).length === 1 ? "" : "s"} ·{" "}
                {r.datasets.filter((d) => d.created).length} empty dataset{r.datasets.filter((d) => d.created).length === 1 ? "" : "s"}
              </p>
              {r.skipped.length ? <p className="mt-1 text-[12px] text-muted">Already there: {r.skipped.join(", ")}</p> : null}
              <Link href={`/teams/${r.team}`} className="mt-3 inline-flex items-center gap-1 text-[13px] font-medium text-accent hover:underline">
                Open the room <ArrowRight className="size-3.5" />
              </Link>
            </div>
          );
        })}
      </div>
    </Card>
  );
}

export default function OnboardingPage() {
  const perms = usePermissions();
  const discover = useOnboardingDiscover();
  const apply = useOnboardingApply();
  const [url, setUrl] = useState("");
  const [proposal, setProposal] = useState<OnboardingProposal | null>(null);
  const [cities, setCities] = useState<string[]>([]);
  const [courses, setCourses] = useState<string[]>([]);
  const [templates, setTemplates] = useState<string[]>([]);
  const [feeds, setFeeds] = useState<string[]>([]);
  const [rooms, setRooms] = useState<string[]>(["seo", "leads"]);
  const result = discover.data;

  const read = (e: FormEvent) => {
    e.preventDefault();
    const target = normaliseUrl(url);
    if (!target) return;
    setProposal(null);
    apply.reset();
    discover.mutate(target, {
      onSuccess: (r) => {
        if (r.ok && r.proposal) {
          setProposal(r.proposal);
          setCities(r.proposal.cities);
          setCourses(r.proposal.courses);
          setTemplates(r.proposal.seed_templates);
          setFeeds(r.proposal.feeds);
        }
      },
    });
  };

  const activate = () => {
    if (!proposal) return;
    apply.mutate({ website: proposal.website, cities, courses, seed_templates: templates, feeds, teams: rooms, profile: proposal.profile ?? null });
  };

  const manage = perms.reason("agents.manage");

  return (
    <div className="w-full max-w-none">
      <PageHeader
        title="Onboard a website"
        subtitle="The onboarding agent reads the site (sitemap, pages, feeds) and proposes a configuration from what it actually finds. You review and edit every value before any room is activated."
      />

      {/* Step 1: website */}
      <Card className="p-4">
        <form onSubmit={read} className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <label className="block flex-1">
            <span className="mb-1 block text-xs font-medium text-ink-2">Website</span>
            <span className="relative block">
              <Globe className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
              <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.your-college-site.com" className="h-10 pl-9" required />
            </span>
          </label>
          <Button type="submit" variant="primary" size="lg" loading={discover.isPending} disabledReason={manage} icon={<Rocket className="size-4" />}>
            Read the site
          </Button>
        </form>
        <p className="mt-2 text-xs text-muted">Public pages only. robots.txt and per-domain rate limits are respected; nothing is posted to the site.</p>
      </Card>

      {discover.isPending ? (
        <Card className="mt-6 flex items-center gap-3 p-4">
          <Spinner />
          <div>
            <p className="text-[13.5px] font-medium text-ink">Reading the website…</p>
            <p className="text-[12.5px] text-muted">Sitemap → pages → text extraction → proposal. Small sites take under a minute.</p>
          </div>
        </Card>
      ) : null}

      {discover.isError ? (
        <Banner tone="bad" title="Could not run the onboarding agent" className="mt-6">
          {errorMessage(discover.error)}
        </Banner>
      ) : null}

      {result && !result.ok ? (
        <Card className="mt-6 overflow-hidden">
          <Banner tone="bad" title="The site could not be read" className="m-4">
            {result.error ?? "No usable pages were found."}
          </Banner>
          {result.logs.length ? (
            <ol className="space-y-1 px-5 pb-4 font-mono text-[12px]">
              {result.logs.slice(-12).map((l, i) => (
                <li key={i} className={l.level === "error" ? "text-bad" : l.level === "warn" ? "text-warn" : "text-ink-2"}>
                  {l.message}
                </li>
              ))}
            </ol>
          ) : null}
        </Card>
      ) : null}

      {/* Step 2: review the proposal */}
      {proposal ? (
        <div className="mt-6 space-y-4">
          <Card>
            <CardHeader title="What the agent found" subtitle={`${proposal.pages_read} page${proposal.pages_read === 1 ? "" : "s"} read on ${proposal.domain ?? proposal.website}`} />
            <div className="grid gap-4 p-4 sm:grid-cols-2 lg:grid-cols-4">
              <Fact label="Brand" value={proposal.brand_name} />
              <Fact label="Platform" value={proposal.platform && proposal.platform !== "unknown" ? titleCase(proposal.platform) : null} />
              <Fact label="Suggested schedule" value={proposal.schedule} />
              <Fact label="Sitemaps" value={proposal.sitemaps.length ? `${proposal.sitemaps.length} found` : null} />
            </div>
            {proposal.brand_voice ? (
              <div className="border-t border-line px-5 py-4">
                <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Brand voice</p>
                <p className="mt-1 text-[13px] leading-relaxed text-ink-2">{proposal.brand_voice}</p>
              </div>
            ) : null}
            {proposal.suggested_connections.length || proposal.dataset_fields.length ? (
              <div className="grid gap-4 border-t border-line px-5 py-4 sm:grid-cols-2">
                <div>
                  <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Suggested connections</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {proposal.suggested_connections.length ? proposal.suggested_connections.map((c) => <Badge key={c}>{c}</Badge>) : <span className="text-[13px] text-muted">none</span>}
                  </div>
                </div>
                <div>
                  <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Local data fields seen on the site</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {proposal.dataset_fields.length ? proposal.dataset_fields.map((f) => <Badge key={f}>{f.replace(/_/g, " ")}</Badge>) : <span className="text-[13px] text-muted">none</span>}
                  </div>
                </div>
              </div>
            ) : null}
          </Card>

          {proposal.profile ? <ProfileCard profile={proposal.profile} /> : null}

          <Card>
            <CardHeader title="Your configuration" subtitle="Edit anything. These values become the rules of the Keyword & Locale Engine and the Topic Finder." />
            <div className="grid gap-4 p-4 md:grid-cols-2">
              <ChipEditor label="Cities" values={cities} onChange={setCities} placeholder="Add a city" hint={proposal.profile && !proposal.profile.local ? "Optional. Your business is not city-based, so leave this empty unless you serve specific cities." : "City slugs like pune, mumbai. Only cities found on the site are proposed."} />
              <ChipEditor label="Courses" values={courses} onChange={setCourses} placeholder="Add a course" hint={proposal.profile && !proposal.profile.local ? "Optional. Only for colleges and course providers." : "e.g. btech, mba, bca"} />
              <ChipEditor label="Seed keyword templates" values={templates} onChange={setTemplates} placeholder="best {course} colleges in {city}" hint="Use {city} and {course} as placeholders." />
              <ChipEditor label="News / blog feeds" values={feeds} onChange={setFeeds} placeholder="https://…/feed" hint="RSS or Atom feeds the Topic Finder may read." />
            </div>
          </Card>

          {proposal.evidence.length ? (
            <Card className="overflow-hidden">
              <CardHeader title="Where each value came from" subtitle="The agent only proposes what it read. Check a source if a value looks wrong." />
              <div className="max-h-[360px] overflow-auto">
                <table className="data-table w-full text-[13px]">
                  <thead>
                    <tr>
                      <th className={th}>Field</th>
                      <th className={th}>Value</th>
                      <th className={th}>Found on</th>
                    </tr>
                  </thead>
                  <tbody>
                    {proposal.evidence.map((ev, i) => (
                      <tr key={`${ev.field}-${ev.value}-${i}`}>
                        <td className={cn(td, "text-ink-2")}>{titleCase(ev.field)}</td>
                        <td className={cn(td, "font-medium text-ink")}>{ev.value}</td>
                        <td className={td}>
                          <a href={ev.found_on} target="_blank" rel="noopener noreferrer" className="inline-flex max-w-[360px] items-center gap-1 text-[12.5px] text-ink-2 hover:text-accent" title={ev.found_on}>
                            <span className="truncate">{ev.found_on}</span>
                            <ExternalLink className="size-3 shrink-0" aria-hidden />
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          ) : null}

          {/* Step 3: rooms */}
          <Card className="p-4">
            <p className="text-[14px] font-semibold text-ink">Activate rooms</p>
            <p className="mt-0.5 text-[12.5px] text-ink-2">Each room installs its agents, empty datasets and workflows. Publishing, CRM pushes and code changes always wait for approval.</p>
            <div className="mt-4 grid gap-3 md:grid-cols-2">
              {ROOMS.map((r) => {
                const on = rooms.includes(r.key);
                return (
                  <button
                    key={r.key}
                    type="button"
                    aria-pressed={on}
                    onClick={() => setRooms((xs) => (on ? xs.filter((x) => x !== r.key) : [...xs, r.key]))}
                    className={cn("lift flex items-start gap-3 rounded-xl border p-4 text-left", on ? "border-accent/50 bg-accent-soft" : "border-line bg-surface hover:border-line-strong")}
                  >
                    <span className={cn("mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md border", on ? "border-accent bg-accent-solid text-accent-ink" : "border-line-strong bg-surface")}>
                      {on ? <Check className="size-3.5" strokeWidth={3} /> : null}
                    </span>
                    <span>
                      <span className="block text-[14px] font-semibold text-ink">{r.name}</span>
                      <span className="mt-0.5 block text-[12.5px] text-ink-2">{r.blurb}</span>
                    </span>
                  </button>
                );
              })}
            </div>
            <div className="mt-5 flex flex-wrap items-center gap-3">
              <Button
                variant="primary"
                size="lg"
                icon={<Plus className="size-4" />}
                loading={apply.isPending}
                disabledReason={manage ?? (!rooms.length ? "Pick at least one room" : null)}
                onClick={activate}
              >
                Activate {rooms.length === 1 ? "1 room" : `${rooms.length} rooms`}
              </Button>
              <span className="text-[12.5px] text-muted">You can change every setting later in each agent&apos;s Customise tab (versioned).</span>
            </div>
            {apply.isError ? (
              <Banner tone="bad" title="Activation failed" className="mt-4">
                {errorMessage(apply.error)}
              </Banner>
            ) : null}
          </Card>

          {apply.data ? <Reports reports={apply.data.reports} /> : null}
        </div>
      ) : null}
    </div>
  );
}

function ProfileCard({ profile }: { profile: BusinessProfile }) {
  return (
    <Card>
      <CardHeader title="What your business is" subtitle={profile.site_type_label} />
      <div className="space-y-3 px-5 pb-4">
        {profile.summary ? <p className="text-[13px] leading-relaxed text-ink-2">{profile.summary}</p> : null}
        {profile.audience ? <p className="text-[12.5px] text-muted">For: {profile.audience}</p> : null}
        {profile.topics.length ? (
          <div>
            <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Subjects blogs will cover</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">{profile.topics.slice(0, 12).map((t) => <Badge key={t}>{t}</Badge>)}</div>
          </div>
        ) : null}
        <div>
          <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Features for your site</p>
          <ul className="mt-1.5 space-y-1">
            {Object.entries(profile.features).map(([k, f]) => (
              <li key={k} className="text-[12.5px] text-ink-2">
                <span className={f.on ? "font-medium text-emerald-700" : "font-medium text-muted"}>{f.on ? "On" : "Skipped"}</span>
                {" · "}
                <span className="font-medium">{k.replace(/_/g, " ")}</span>: {f.why}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Card>
  );
}
