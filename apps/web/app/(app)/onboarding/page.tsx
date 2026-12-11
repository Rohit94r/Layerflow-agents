"use client";

// Onboarding wizard: one question per screen. The Client Onboarding agent reads the website first (sitemap, pages,
// brand colours / fonts / logo, contacts, own photos, what to fix) and pre-fills every answer from what it actually
// found; the client corrects anything, connects (or skips) services, picks the rooms and activates them. Answers are
// saved with the business profile and become the agents' settings. Nothing is invented.
import { ArrowLeft, ArrowRight, Check, ExternalLink, Globe, Plus, Rocket, SkipForward } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { BrandKitPreview, ChipEditor, CopyPromptButton, FixList, MultiChoice } from "@/components/onboarding/fields";
import { usePermissions } from "@/components/platform/kit";
import { Badge, Banner, Button, Card, Input, PageHeader, Spinner, Toggle, cn } from "@/components/ui";
import { useOnboardingApply, useOnboardingCatalog, useOnboardingDiscover } from "@/lib/aentazo-api";
import type { InstallReport, OnboardingAnswers, OnboardingCatalog, OnboardingProposal } from "@/lib/aentazo-types";
import { errorMessage, get } from "@/lib/api";
import { titleCase } from "@/lib/format";

const PRODUCT_TYPES = ["Software / SaaS", "Online shop", "Local business / clinic / store", "College / courses", "Agency / services", "Blog / media", "Marketplace"];
const SITE_TYPE_TO_PRODUCT: Record<string, string> = {
  saas: "Software / SaaS",
  ecommerce: "Online shop",
  local_business: "Local business / clinic / store",
  education: "College / courses",
  agency: "Agency / services",
  publisher: "Blog / media",
};
const AUDIENCES = ["Students", "Parents", "Families", "Working professionals", "Small businesses", "Enterprises", "Developers", "Shoppers", "Patients", "Local residents", "Tourists"];
const GOALS = ["More leads / enquiries", "More sales", "Rank in my city", "Rank in more cities", "Get cited by AI search", "Fix technical SEO", "Publish blogs regularly", "Beat competitors"];
const MARKETS = ["My city only", "Several cities", "Whole country", "Worldwide"];
const TONES = [
  { value: "professional", label: "Professional" },
  { value: "friendly", label: "Friendly" },
  { value: "conversational", label: "Conversational" },
  { value: "authoritative", label: "Authoritative" },
  { value: "neutral", label: "Neutral" },
];
const KEY_CONNECTIONS = ["nextjs", "wordpress", "google_search_console", "webhook", "ghost", "telegram", "slack"];

interface ConnectionKind {
  kind: string;
  name: string;
  description: string;
}

interface WizardState {
  url: string;
  brand: string;
  answers: OnboardingAnswers;
  rooms: string[];
}

const EMPTY: WizardState = {
  url: "",
  brand: "",
  answers: { product_types: [], services: [], audiences: [], goals: [], markets: [], cities: [], competitors: [], avoid: [], tone: "professional", posts_per_week: 2, approve_publish: true, connections_skipped: [] },
  rooms: ["seo"],
};

function normaliseUrl(raw: string): string {
  const v = raw.trim();
  if (!v) return "";
  return /^https?:\/\//i.test(v) ? v : `https://${v}`;
}

function Question({ title, help, children }: { title: string; help?: ReactNode; children: ReactNode }) {
  return (
    <div>
      <h2 className="text-[20px] leading-snug font-semibold text-ink">{title}</h2>
      {help ? <p className="mt-1 max-w-2xl text-[13.5px] text-ink-2">{help}</p> : null}
      <div className="mt-5">{children}</div>
    </div>
  );
}

function Summary({ label, value }: { label: string; value: string | string[] | number | boolean | undefined | null }) {
  const text = Array.isArray(value) ? value.join(", ") : typeof value === "boolean" ? (value ? "Yes" : "No") : value;
  return (
    <div className="grid grid-cols-[160px_1fr] gap-3 py-1.5 text-[13px]">
      <span className="text-muted">{label}</span>
      <span className={text ? "text-ink" : "text-muted"}>{text || "—"}</span>
    </div>
  );
}

function Reports({ reports, catalog }: { reports: InstallReport[]; catalog?: OnboardingCatalog }) {
  return (
    <Card className="p-5">
      <div className="flex items-center gap-2">
        <span className="flex size-8 items-center justify-center rounded-full bg-ok text-white">
          <Check className="size-4" strokeWidth={2.6} />
        </span>
        <div>
          <p className="text-[16px] font-semibold text-ink">You are all set</p>
          <p className="text-[12.5px] text-ink-2">Open a room and press Run. You can watch every agent work and see what it changed.</p>
        </div>
      </div>
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        {reports.map((r) => {
          const room = catalog?.rooms.find((x) => x.key === r.team);
          const agents = r.agents.filter((a) => a.created).length;
          return (
            <div key={r.team} className="rounded-xl border border-line p-4">
              <p className="text-[14px] font-semibold text-ink">{room?.name ?? titleCase(r.team)}</p>
              <p className="mt-1 text-[12.5px] text-ink-2">
                {agents} agent{agents === 1 ? "" : "s"} added · {r.pipelines.filter((p) => p.created).length} workflow(s) · {r.datasets.filter((d) => d.created).length} empty dataset(s)
              </p>
              <Link href={`/teams/${r.team}`} className="mt-3 inline-flex items-center gap-1 text-[13px] font-medium text-accent hover:underline">
                Open the room and press Run <ArrowRight className="size-3.5" />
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
  const catalog = useOnboardingCatalog();
  const kinds = useQuery({ queryKey: ["connection-kinds"], queryFn: async () => (await get<{ items: ConnectionKind[] }>("/connection-kinds")).items });
  const [state, setState] = useState<WizardState>(EMPTY);
  const [step, setStep] = useState(0);
  const [proposal, setProposal] = useState<OnboardingProposal | null>(null);
  const [readFor, setReadFor] = useState<string>("");
  const [prefilled, setPrefilled] = useState(false);
  const manage = perms.reason("agents.manage");

  const a = state.answers;
  const setAnswers = (patch: Partial<OnboardingAnswers>) => setState((s) => ({ ...s, answers: { ...s.answers, ...patch } }));

  // Resume an earlier onboarding: its answers, website and rooms pre-fill the wizard (once).
  useEffect(() => {
    const saved = catalog.data?.onboarding;
    if (prefilled || !catalog.data) return;
    setPrefilled(true);
    if (saved) {
      setState((s) => ({
        ...s,
        url: s.url || saved.website || "",
        answers: { ...s.answers, ...saved.answers },
        rooms: saved.rooms?.length ? saved.rooms : s.rooms,
      }));
    } else if (catalog.data.website) {
      setState((s) => ({ ...s, url: s.url || catalog.data!.website || "" }));
    }
  }, [catalog.data, prefilled]);

  const read = () => {
    const target = normaliseUrl(state.url);
    if (!target) return;
    if (target === readFor && (proposal || discover.isError || discover.data)) {
      setStep(1);
      return;
    }
    setProposal(null);
    apply.reset();
    discover.mutate(target, {
      onSuccess: (r) => {
        setReadFor(target);
        if (r.ok && r.proposal) {
          const p = r.proposal;
          setProposal(p);
          const prof = p.profile;
          setState((s) => {
            const ans = s.answers;
            const fill = (cur: string[] | undefined, found: string[]) => (cur && cur.length ? cur : found);
            const product = prof?.site_type ? SITE_TYPE_TO_PRODUCT[prof.site_type] : undefined;
            return {
              ...s,
              brand: s.brand || p.brand_name || prof?.brand || "",
              answers: {
                ...ans,
                product_types: fill(ans.product_types, product ? [product] : []),
                services: fill(ans.services, prof?.offerings ?? []),
                audiences: fill(ans.audiences, prof?.audience ? [prof.audience] : []),
                cities: fill(ans.cities, p.cities.map(titleCase)),
                markets: fill(ans.markets, prof ? (prof.local ? [p.cities.length > 1 ? "Several cities" : "My city only"] : ["Whole country"]) : []),
              },
            };
          });
        }
        setStep(1);
      },
    });
  };

  const fixes = proposal?.site_fixes ?? [];
  const steps = useMemo(
    () => [
      { key: "website", label: "Website" },
      { key: "found", label: "What we found" },
      { key: "product", label: "Product type" },
      { key: "services", label: "Services" },
      { key: "customers", label: "Customers" },
      { key: "goals", label: "Goals" },
      { key: "where", label: "Where you serve" },
      { key: "competitors", label: "Competitors" },
      { key: "voice", label: "Writing" },
      { key: "connections", label: "Connections" },
      { key: "rooms", label: "Rooms" },
      { key: "fixes", label: "Fixes" },
      { key: "review", label: "Review" },
    ],
    [],
  );
  const current = steps[step].key;
  const last = step === steps.length - 1;
  const done = Boolean(apply.data);

  const next = () => {
    if (current === "website") return read();
    if (!last) setStep((s) => s + 1);
  };
  const back = () => setStep((s) => Math.max(0, s - 1));

  const activate = () => {
    const website = normaliseUrl(state.url) || proposal?.website || "";
    const profile = proposal?.profile ? { ...proposal.profile, brand: state.brand || proposal.profile.brand } : null;
    apply.mutate({
      website,
      cities: (a.cities ?? []).map((c) => c.toLowerCase()),
      courses: proposal?.courses ?? [],
      seed_templates: proposal?.seed_templates ?? [],
      feeds: proposal?.feeds ?? [],
      teams: state.rooms,
      profile,
      answers: a,
    });
  };

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Enter" || e.shiftKey || done) return;
    const el = e.target as HTMLElement;
    if (el.tagName === "TEXTAREA" || el.tagName === "BUTTON" || el.tagName === "A") return;
    if (el.tagName === "INPUT" && el.getAttribute("data-wizard-next") !== "true") return;
    e.preventDefault();
    if (!last) next();
  };

  const toggleSkip = (kind: string) =>
    setAnswers({ connections_skipped: (a.connections_skipped ?? []).includes(kind) ? (a.connections_skipped ?? []).filter((k) => k !== kind) : [...(a.connections_skipped ?? []), kind] });

  const shownKinds = (kinds.data ?? []).filter((k) => KEY_CONNECTIONS.includes(k.kind) || proposal?.suggested_connections.includes(k.kind));
  const pct = Math.round(((step + 1) / steps.length) * 100);

  return (
    <div className="w-full max-w-3xl" onKeyDown={onKey}>
      <PageHeader title="Set up your workspace" subtitle="A few quick questions. We read your website first, so most answers are already filled in — just check them." />

      <div className="mb-4">
        <div className="mb-1.5 flex items-center justify-between text-[12px] text-muted">
          <span>
            Step {step + 1} of {steps.length} · {steps[step].label}
          </span>
          <span className="tabular">{pct}%</span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
          <div className="h-full rounded-full bg-accent-solid transition-all" style={{ width: `${pct}%` }} />
        </div>
      </div>

      {done ? (
        <Reports reports={apply.data!.reports} catalog={catalog.data} />
      ) : (
        <Card className="p-6">
          {current === "website" ? (
            <Question title="What is your website?" help="We read your public pages (sitemap, text, colours, fonts, logo, contact details and photos). robots.txt is respected and nothing is posted to your site.">
              <span className="relative block">
                <Globe className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
                <Input
                  autoFocus
                  data-wizard-next="true"
                  value={state.url}
                  onChange={(e) => setState((s) => ({ ...s, url: e.target.value }))}
                  placeholder="https://www.your-site.com"
                  className="h-11 pl-9 text-[14px]"
                />
              </span>
              {discover.isPending ? (
                <div className="mt-4 flex items-center gap-3 rounded-xl border border-line bg-surface-2 p-4">
                  <Spinner />
                  <div>
                    <p className="text-[13.5px] font-medium text-ink">Reading your website…</p>
                    <p className="text-[12.5px] text-muted">Sitemap → pages → brand colours and fonts → what to fix. Small sites take under a minute.</p>
                  </div>
                </div>
              ) : null}
            </Question>
          ) : null}

          {current === "found" ? (
            <Question title="Here is what we found" help="Correct anything that looks wrong. Your agents use these details in every blog, picture and page.">
              {discover.isError || (discover.data && !discover.data.ok) ? (
                <Banner tone="warn" title="We could not read the site" className="mb-4">
                  {discover.isError ? errorMessage(discover.error) : discover.data?.error ?? "No usable pages were found."} You can still answer the questions; the room reads the site again on its first run.
                </Banner>
              ) : null}
              <label className="block max-w-md">
                <span className="mb-1 block text-xs font-medium text-ink-2">Brand name</span>
                <Input value={state.brand} onChange={(e) => setState((s) => ({ ...s, brand: e.target.value }))} placeholder="Your brand" data-wizard-next="true" />
              </label>
              {proposal?.profile ? (
                <div className="mt-4 rounded-xl border border-line p-4">
                  <p className="text-[13px] font-semibold text-ink">{proposal.profile.site_type_label}</p>
                  {proposal.profile.summary ? <p className="mt-1 text-[13px] leading-relaxed text-ink-2">{proposal.profile.summary}</p> : null}
                  <p className="mt-1 text-[12px] text-muted">{proposal.pages_read} page(s) read{proposal.platform && proposal.platform !== "unknown" ? ` · built with ${titleCase(proposal.platform)}` : ""}</p>
                </div>
              ) : null}
              <div className="mt-4 rounded-xl border border-line p-4">
                <BrandKitPreview kit={proposal?.brand_kit} imagesFound={proposal?.images_found} />
              </div>
            </Question>
          ) : null}

          {current === "product" ? (
            <Question title="What do you sell?" help="Pick everything that fits. It decides which SEO features switch on (city pages only for local businesses, comparisons for products…).">
              <MultiChoice options={PRODUCT_TYPES} values={a.product_types ?? []} onChange={(v) => setAnswers({ product_types: v })} />
            </Question>
          ) : null}

          {current === "services" ? (
            <Question title="Your main products or services" help="The writers build blogs and city pages around these. Press Enter after each one.">
              <ChipEditor values={a.services ?? []} onChange={(v) => setAnswers({ services: v })} placeholder="e.g. Teeth whitening" />
            </Question>
          ) : null}

          {current === "customers" ? (
            <Question title="Who are your customers?" help="Blogs are written for these people.">
              <MultiChoice options={AUDIENCES} values={a.audiences ?? []} onChange={(v) => setAnswers({ audiences: v })} />
            </Question>
          ) : null}

          {current === "goals" ? (
            <Question title="What do you want from SEO?" help="Pick your goals. The report each week measures progress against them.">
              <MultiChoice options={GOALS} values={a.goals ?? []} onChange={(v) => setAnswers({ goals: v })} />
            </Question>
          ) : null}

          {current === "where" ? (
            <Question title="Where are your customers?" help="Every city you list gets its own city page, built and checked by the Location & Geo SEO Manager (with schema and a location sitemap). Big cities you did not list are only suggested.">
              <MultiChoice options={MARKETS} values={a.markets ?? []} onChange={(v) => setAnswers({ markets: v })} allowOther={false} />
              <div className="mt-5">
                <p className="mb-1.5 text-xs font-medium text-ink-2">Cities you serve</p>
                <ChipEditor values={a.cities ?? []} onChange={(v) => setAnswers({ cities: v })} placeholder="Add a city, e.g. Pune" hint="Leave empty if you sell online everywhere." />
              </div>
            </Question>
          ) : null}

          {current === "competitors" ? (
            <Question title="Who are your competitors?" help="Optional. Their new posts become topic ideas and SEO Autopilot checks them every run.">
              <ChipEditor values={a.competitors ?? []} onChange={(v) => setAnswers({ competitors: v })} placeholder="https://competitor.com" />
            </Question>
          ) : null}

          {current === "voice" ? (
            <Question title="How should we write?">
              <div className="space-y-5">
                <div>
                  <p className="mb-2 text-xs font-medium text-ink-2">Tone of voice</p>
                  <div className="flex flex-wrap gap-2">
                    {TONES.map((t) => (
                      <button
                        key={t.value}
                        type="button"
                        aria-pressed={a.tone === t.value}
                        onClick={() => setAnswers({ tone: t.value })}
                        className={cn("rounded-full border px-3.5 py-1.5 text-[13px]", a.tone === t.value ? "border-accent bg-accent-soft font-medium text-ink" : "border-line bg-surface text-ink-2 hover:border-line-strong")}
                      >
                        {t.label}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <p className="mb-1.5 text-xs font-medium text-ink-2">Words we must never use</p>
                  <ChipEditor values={a.avoid ?? []} onChange={(v) => setAnswers({ avoid: v })} placeholder="e.g. cheapest" />
                </div>
                <label className="block max-w-[220px]">
                  <span className="mb-1 block text-xs font-medium text-ink-2">Blogs per week</span>
                  <Input type="number" min={0} max={50} value={a.posts_per_week ?? 0} onChange={(e) => setAnswers({ posts_per_week: Number(e.target.value) || 0 })} data-wizard-next="true" />
                </label>
                <Toggle checked={Boolean(a.approve_publish)} onChange={(v) => setAnswers({ approve_publish: v })} label="Ask me before anything is published" />
              </div>
            </Question>
          ) : null}

          {current === "connections" ? (
            <Question title="Connect your tools" help="Connections let the room publish to your site and read Search Console. Connect what you have now and skip the rest — you can add them any time.">
              {kinds.isPending ? (
                <Spinner />
              ) : shownKinds.length ? (
                <ul className="divide-y divide-line rounded-xl border border-line">
                  {shownKinds.map((k) => {
                    const suggested = proposal?.suggested_connections.includes(k.kind);
                    const skipped = (a.connections_skipped ?? []).includes(k.kind);
                    return (
                      <li key={k.kind} className={cn("flex flex-wrap items-center gap-3 px-4 py-3", skipped && "opacity-60")}>
                        <div className="min-w-0 flex-1">
                          <p className="text-[13.5px] font-medium text-ink">
                            {k.name} {suggested ? <Badge tone="accent">Recommended for your site</Badge> : null} {skipped ? <Badge>Skipped</Badge> : null}
                          </p>
                          <p className="mt-0.5 text-[12.5px] text-ink-2">{k.description}</p>
                        </div>
                        <a href={`/connections?kind=${encodeURIComponent(k.kind)}`} target="_blank" rel="noopener noreferrer">
                          <Button size="sm" variant="secondary" icon={<ExternalLink className="size-3.5" />}>
                            Connect
                          </Button>
                        </a>
                        <Button size="sm" variant="ghost" onClick={() => toggleSkip(k.kind)}>
                          {skipped ? "Undo skip" : "Skip for now"}
                        </Button>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p className="text-[13px] text-muted">No connection types are available on this server.</p>
              )}
            </Question>
          ) : null}

          {current === "rooms" ? (
            <Question title="Which agent rooms do you want?" help="Each room installs its agents, empty datasets and workflows. Nothing runs until you press Run.">
              {catalog.isPending ? (
                <Spinner />
              ) : (
                <div className="grid gap-3 md:grid-cols-2">
                  {(catalog.data?.rooms ?? []).map((r) => {
                    const on = state.rooms.includes(r.key);
                    return (
                      <button
                        key={r.key}
                        type="button"
                        aria-pressed={on}
                        onClick={() => setState((s) => ({ ...s, rooms: on ? s.rooms.filter((x) => x !== r.key) : [...s.rooms, r.key] }))}
                        className={cn("lift flex items-start gap-3 rounded-xl border p-4 text-left", on ? "border-accent/50 bg-accent-soft" : "border-line bg-surface hover:border-line-strong")}
                      >
                        <span className={cn("mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md border", on ? "border-accent bg-accent-solid text-accent-ink" : "border-line-strong bg-surface")}>
                          {on ? <Check className="size-3.5" strokeWidth={3} /> : null}
                        </span>
                        <span className="min-w-0">
                          <span className="flex flex-wrap items-center gap-1.5 text-[14px] font-semibold text-ink">
                            {r.name}
                            {r.recommended ? <Badge tone="accent">Recommended</Badge> : null}
                            {r.activated ? <Badge tone="ok">Active</Badge> : null}
                          </span>
                          <span className="mt-0.5 block text-[12.5px] text-ink-2">{r.tagline}</span>
                          <span className="mt-0.5 block text-[11.5px] text-muted">{r.agents} agents</span>
                        </span>
                      </button>
                    );
                  })}
                  {(catalog.data?.coming_soon ?? []).map((r) => (
                    <div key={r.key} className="flex cursor-not-allowed items-start gap-3 rounded-xl border border-dashed border-line bg-surface-2 p-4 opacity-70" aria-disabled="true">
                      <span className="mt-0.5 size-5 shrink-0 rounded-md border border-line" />
                      <span>
                        <span className="flex items-center gap-1.5 text-[14px] font-semibold text-ink-2">
                          {r.name} <Badge>Coming soon</Badge>
                        </span>
                        <span className="mt-0.5 block text-[12.5px] text-muted">{r.tagline}</span>
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </Question>
          ) : null}

          {current === "fixes" ? (
            <Question title="What to fix on your website" help="We checked the pages we read. Hand this to whoever edits your site — or let your coding agent do it.">
              {fixes.length ? (
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-2 text-[13px]">
                    <Badge tone="bad">{proposal?.fix_summary?.critical ?? 0} critical</Badge>
                    <Badge tone="warn">{proposal?.fix_summary?.major ?? 0} major</Badge>
                    <Badge>{proposal?.fix_summary?.minor ?? 0} minor</Badge>
                    <span className="text-muted">on {proposal?.fix_summary?.pages ?? fixes.length} page(s)</span>
                  </div>
                  <div className="rounded-xl border border-accent/40 bg-accent-soft p-4">
                    <CopyPromptButton prompt={proposal?.fix_prompt ?? ""} />
                    <ol className="mt-3 list-decimal space-y-0.5 pl-5 text-[13px] text-ink-2">
                      <li>Copy the prompt.</li>
                      <li>Paste it into Claude Code, Cursor or send it to your developer.</li>
                      <li>Deploy the changes to your site.</li>
                      <li>Run the SEO room: it checks the live pages and confirms each fix.</li>
                    </ol>
                  </div>
                  <FixList fixes={fixes} />
                </div>
              ) : (
                <p className="text-[13.5px] text-ink-2">{proposal ? "The pages we read have no SEO issues to fix right now. The SEO room audits the whole site on its first run." : "We could not read your site yet, so there is nothing to show. The SEO room audits the whole site on its first run."}</p>
              )}
            </Question>
          ) : null}

          {current === "review" ? (
            <Question title="Ready to go?" help="Check your answers, then activate. You can change everything later in each room's settings.">
              <div className="divide-y divide-line rounded-xl border border-line px-4 py-2">
                <Summary label="Website" value={normaliseUrl(state.url)} />
                <Summary label="Brand" value={state.brand} />
                <Summary label="You sell" value={a.product_types} />
                <Summary label="Services" value={a.services} />
                <Summary label="Customers" value={a.audiences} />
                <Summary label="Goals" value={a.goals} />
                <Summary label="Markets" value={a.markets} />
                <Summary label="Cities (city pages)" value={a.cities} />
                <Summary label="Competitors" value={a.competitors} />
                <Summary label="Tone" value={a.tone} />
                <Summary label="Never use" value={a.avoid} />
                <Summary label="Blogs per week" value={a.posts_per_week} />
                <Summary label="Approve before publishing" value={a.approve_publish} />
                <Summary label="Skipped connections" value={a.connections_skipped} />
                <Summary label="Rooms" value={state.rooms.map((k) => catalog.data?.rooms.find((r) => r.key === k)?.name ?? titleCase(k))} />
              </div>
              {apply.isError ? (
                <Banner tone="bad" title="Activation failed" className="mt-4">
                  {errorMessage(apply.error)}
                </Banner>
              ) : null}
            </Question>
          ) : null}

          <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
            <Button variant="ghost" icon={<ArrowLeft className="size-4" />} onClick={back} disabledReason={step === 0 ? "This is the first step" : null}>
              Back
            </Button>
            <div className="flex items-center gap-2">
              {current !== "website" && !last ? (
                <Button variant="ghost" icon={<SkipForward className="size-4" />} onClick={() => setStep((s) => s + 1)}>
                  Skip
                </Button>
              ) : null}
              {current === "website" && (discover.isError || (discover.data && !discover.data.ok)) ? (
                <Button variant="ghost" icon={<SkipForward className="size-4" />} onClick={() => setStep(1)} disabledReason={!state.url.trim() ? "Enter your website first" : null}>
                  Continue anyway
                </Button>
              ) : null}
              {last ? (
                <Button
                  variant="primary"
                  size="lg"
                  icon={<Plus className="size-4" />}
                  loading={apply.isPending}
                  disabledReason={manage ?? (!state.rooms.length ? "Pick at least one room" : !state.url.trim() ? "Enter your website (step 1)" : null)}
                  onClick={activate}
                >
                  Activate {state.rooms.length === 1 ? "1 room" : `${state.rooms.length} rooms`}
                </Button>
              ) : (
                <Button
                  variant="primary"
                  size="lg"
                  icon={current === "website" ? <Rocket className="size-4" /> : <ArrowRight className="size-4" />}
                  loading={discover.isPending}
                  disabledReason={current === "website" ? (manage ?? (!state.url.trim() ? "Enter your website" : null)) : null}
                  onClick={next}
                >
                  {current === "website" ? "Read my website" : "Next"}
                </Button>
              )}
            </div>
          </div>
          <p className="mt-2 text-right text-[11.5px] text-muted">Tip: press Enter to go to the next step.</p>
        </Card>
      )}
    </div>
  );
}
