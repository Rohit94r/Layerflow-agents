"use client";

// Lead Generation onboarding: six short steps (business & ICP, sources & geography, scoring rules, outreach identity,
// connections, approvals & schedule). Answers use the namespaced lead_* keys; completing installs ONLY the Lead
// Generation room (POST /onboarding/apply with room "leads"). The SEO room and its agents are never touched.
// "Save Draft" keeps a half-done wizard in its own slot, separate from the SEO draft. Nothing is invented.
import { ArrowLeft, ArrowRight, Building2, Check, CheckCircle2, Circle, ExternalLink, Link2, Mail, MapPin, Plug, ShieldCheck, SlidersHorizontal, Target, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { ChipEditor, MultiChoice, SuggestChips } from "@/components/onboarding/fields";
import { usePermissions } from "@/components/platform/kit";
import { Badge, Banner, Button, Card, Input, Select, Spinner, Textarea, cn } from "@/components/ui";
import { useOnboardingApply, useOnboardingCatalog, useOnboardingDraft, useWorkspaceConnections } from "@/lib/aentazo-api";
import type { OnboardingAnswers } from "@/lib/aentazo-types";
import { errorMessage } from "@/lib/api";

const INDUSTRIES = ["Healthcare", "Education", "Real estate", "Manufacturing", "Finance", "Retail", "Hospitality", "Legal", "Technology", "Marketing"];
const BUSINESS_MODELS = [
  { value: "saas", label: "SaaS" },
  { value: "agency", label: "Agency" },
  { value: "ecommerce", label: "E-commerce" },
  { value: "education", label: "Education" },
  { value: "services", label: "Services" },
  { value: "manufacturing", label: "Manufacturing" },
  { value: "other", label: "Other" },
];
const ROLES = ["founder", "co-founder", "ceo", "owner", "director", "head", "vp", "principal", "partner", "managing"];
const INTENT_SOURCES = ["apply_form", "callback", "demo_request", "pricing_page", "referral"];
const CTAS = ["Book a call", "Book a Demo", "Get a Quote", "Reply to this email", "Start Free Trial"];
const TONES = [
  { value: "friendly", label: "Friendly" },
  { value: "professional", label: "Professional" },
  { value: "direct", label: "Direct" },
];
const CATEGORIES = [
  { value: "hot", label: "Hot leads only" },
  { value: "warm", label: "Warm and hot leads" },
  { value: "cold", label: "Every lead" },
];
const CONNECTION_KINDS = [
  { kind: "rest_api", label: "CRM (REST API)", hint: "Hot and warm leads are pushed here after your approval." },
  { kind: "instantly", label: "Instantly", hint: "Creates A/B outreach campaigns after your approval." },
  { kind: "email_smtp", label: "Gmail / SMTP", hint: "Sends welcome emails after your approval (Gmail: app password)." },
  { kind: "telegram", label: "Telegram", hint: "Tells your team about new leads after your approval." },
  { kind: "serpapi", label: "Maps search: SerpAPI", hint: "Finds businesses on Google Maps." },
  { kind: "google_places", label: "Maps search: Google Places", hint: "Finds businesses with the Places API." },
  { kind: "apify", label: "Maps search: Apify", hint: "Finds businesses with an Apify Google Maps actor." },
];

type StepKey = "business" | "sources" | "scoring" | "outreach" | "connections" | "approvals";
const STEPS: { key: StepKey; label: string; title: string; subtitle: string; icon: LucideIcon }[] = [
  { key: "business", label: "Business & ICP", title: "Business & ideal customer", subtitle: "What you sell and who you want as a customer.", icon: Building2 },
  { key: "sources", label: "Sources & Geography", title: "Sources & geography", subtitle: "Where the room should look for leads and where you operate.", icon: MapPin },
  { key: "scoring", label: "Lead Scoring Rules", title: "Lead scoring rules", subtitle: "Fixed, transparent rules. The same lead always gets the same score.", icon: Target },
  { key: "outreach", label: "Outreach Identity", title: "Outreach identity", subtitle: "Who your emails come from and how they sound.", icon: Mail },
  { key: "connections", label: "Connections", title: "Connections", subtitle: "Optional. Connect now or skip and do it later from Connections.", icon: Plug },
  { key: "approvals", label: "Approvals & Schedule", title: "Approvals & schedule", subtitle: "Nothing is sent to a lead, a CRM or a channel without your approval, unless you switch it off.", icon: ShieldCheck },
];

const DEFAULTS: OnboardingAnswers = {
  lead_region: "IN",
  lead_budget_threshold: 100000,
  lead_max_timeline_days: 90,
  lead_high_intent_sources: ["apply_form", "callback"],
  lead_decision_roles: ["founder", "ceo", "owner", "director"],
  lead_crm_min_category: "warm",
  lead_tone: "professional",
  lead_approve_crm_push: true,
  lead_approve_notify: true,
  lead_approve_outreach: true,
  lead_weekly_intel: false,
};

const blank = (v: unknown) => v === undefined || v === null || (typeof v === "string" && !v.trim()) || (Array.isArray(v) && v.length === 0);
const normaliseUrl = (raw: string) => {
  const v = raw.trim();
  return !v ? "" : /^https?:\/\//i.test(v) ? v : `https://${v}`;
};

function missing(step: StepKey, url: string, a: OnboardingAnswers): Record<string, string> {
  const out: Record<string, string> = {};
  if (step === "business") {
    if (!url.trim()) out.url = "Enter your website";
    if (blank(a.business_name)) out.business_name = "Enter your business name";
    if (blank(a.description)) out.description = "Say what you sell";
    if (blank(a.ideal_customer)) out.ideal_customer = "Describe your ideal customer";
  }
  if (step === "sources" && blank(a.lead_start_urls) && blank(a.lead_search_queries) && blank(a.lead_maps_queries)) {
    out.sources = "Add at least one directory page, search or maps query";
  }
  if (step === "outreach" && !blank(a.lead_sender_email) && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(a.lead_sender_email ?? "")) {
    out.lead_sender_email = "Enter a valid email address";
  }
  return out;
}

function L({ label, required, optional, error, hint, children, className }: { label: string; required?: boolean; optional?: boolean; error?: string; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={className}>
      <p className="mb-1.5 text-[13px] font-semibold text-ink">
        {label}
        {required ? <span className="ml-0.5 text-bad">*</span> : null}
        {optional ? <span className="ml-1 font-normal text-muted">(Optional)</span> : null}
      </p>
      {children}
      {error ? <p className="mt-1 text-[12px] text-bad">{error}</p> : hint ? <p className="mt-1 text-[12px] text-muted">{hint}</p> : null}
    </div>
  );
}

function Toggle({ on, onChange, title, body }: { on: boolean; onChange: (v: boolean) => void; title: string; body: string }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={() => onChange(!on)}
      className={cn("flex items-start gap-3 rounded-xl border p-4 text-left transition-colors", on ? "border-accent bg-accent-soft" : "border-line hover:border-line-strong")}
    >
      <span className={cn("mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md border", on ? "border-accent bg-accent-solid text-accent-ink" : "border-line-strong")}>{on ? <Check className="size-3" strokeWidth={3} /> : null}</span>
      <span>
        <span className="block text-[13.5px] font-semibold text-ink">{title}</span>
        <span className="mt-0.5 block text-[12px] text-ink-2">{body}</span>
      </span>
    </button>
  );
}

export function LeadWizard() {
  const perms = usePermissions();
  const apply = useOnboardingApply();
  const draft = useOnboardingDraft();
  const catalog = useOnboardingCatalog();
  const connections = useWorkspaceConnections();
  const [url, setUrl] = useState("");
  const [a, setA] = useState<OnboardingAnswers>(DEFAULTS);
  const [step, setStep] = useState(0);
  const [visited, setVisited] = useState<Set<number>>(new Set([0]));
  const [tried, setTried] = useState(false);
  const [prefilled, setPrefilled] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);
  const manage = perms.reason("agents.manage");
  const set = (patch: Partial<OnboardingAnswers>) => setA((s) => ({ ...s, ...patch }));
  const current = STEPS[step];
  const errors = tried ? missing(current.key, url, a) : {};
  const last = step === STEPS.length - 1;
  const pct = Math.round(((step + 1) / STEPS.length) * 100);

  // Resume: this room's own draft, then an earlier lead onboarding (to edit it), then the workspace website.
  useEffect(() => {
    if (prefilled || !catalog.data) return;
    setPrefilled(true);
    const d = catalog.data.draft_leads;
    const saved = catalog.data.onboarding;
    const savedLead = saved?.rooms?.includes("leads") ? saved : null;
    if (d) {
      setUrl(d.website || "");
      setA((s) => ({ ...s, ...d.answers }));
      const at = Math.min(STEPS.length - 1, d.step || 0);
      setStep(at);
      setVisited(new Set(Array.from({ length: at + 1 }, (_, i) => i)));
      setSavedAt(d.saved_at);
    } else if (savedLead) {
      setUrl(savedLead.website || "");
      setA((s) => ({ ...s, ...savedLead.answers }));
    } else {
      setUrl(catalog.data.website || "");
      const prior = catalog.data.onboarding?.answers;
      if (prior) setA((s) => ({ ...s, business_name: prior.business_name ?? s.business_name, description: prior.description ?? s.description, ideal_customer: prior.ideal_customer ?? s.ideal_customer, cities: prior.cities ?? s.cities }));
    }
  }, [catalog.data, prefilled]);

  const saveDraft = (at = step) => {
    if (manage) return;
    draft.mutate({ website: normaliseUrl(url), answers: a, rooms: ["leads"], step: at }, { onSuccess: (r) => setSavedAt(r.draft.saved_at) });
  };
  const go = (i: number) => {
    setTried(false);
    setStep(i);
    setVisited((v) => new Set(v).add(i));
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const complete = () => {
    const bad = STEPS.findIndex((s) => Object.keys(missing(s.key, url, a)).length);
    if (bad >= 0) {
      go(bad);
      setTried(true);
      return;
    }
    apply.mutate({
      website: normaliseUrl(url),
      cities: (a.cities ?? []).map((c) => c.toLowerCase()),
      courses: [],
      seed_templates: [],
      feeds: [],
      teams: ["leads"],
      room: "leads",
      answers: a,
    });
  };
  const saveAndNext = () => {
    setTried(true);
    if (Object.keys(missing(current.key, url, a)).length) return;
    if (last) return complete();
    saveDraft(step + 1);
    go(step + 1);
  };

  const skipped = a.connections_skipped ?? [];
  const toggleSkip = (kind: string) => set({ connections_skipped: skipped.includes(kind) ? skipped.filter((k) => k !== kind) : [...skipped, kind] });

  if (apply.data) {
    const rep = apply.data.reports.find((r) => r.team === "leads");
    return (
      <Card className="p-6">
        <div className="flex items-center gap-3">
          <span className="flex size-10 items-center justify-center rounded-full bg-ok text-white">
            <Check className="size-5" strokeWidth={2.6} />
          </span>
          <div>
            <p className="text-[18px] font-semibold text-ink">Lead Generation room is ready</p>
            <p className="text-[13px] text-ink-2">Your answers are now the agents&apos; settings. Every table starts empty and fills from real runs. Nothing is sent without your approval unless you switched it off.</p>
          </div>
        </div>
        {rep ? (
          <p className="mt-4 text-[12.5px] text-ink-2">
            {rep.agents.filter((x) => x.created).length} agent(s) added · {rep.pipelines.filter((p) => p.created).length} workflow(s) · {rep.datasets.filter((d) => d.created).length} empty dataset(s)
          </p>
        ) : null}
        <Link href="/teams/leads" className="mt-3 inline-flex items-center gap-1 text-[13px] font-medium text-accent hover:underline">
          Open the room and press Run <ArrowRight className="size-3.5" />
        </Link>
      </Card>
    );
  }

  return (
    <Card className="overflow-hidden p-0">
      <div className="grid md:grid-cols-[230px_1fr]">
        <nav className="border-b border-line bg-surface-2/40 p-4 md:border-r md:border-b-0" aria-label="Lead Generation onboarding steps">
          <p className="mb-4 flex items-center gap-2 px-2 text-[14px] font-bold text-ink">
            <span className="flex size-7 items-center justify-center rounded-lg bg-accent-solid text-accent-ink">
              <Target className="size-4" />
            </span>
            Lead Generation
          </p>
          <ol className="flex gap-1 overflow-x-auto md:flex-col md:overflow-visible">
            {STEPS.map((s, i) => {
              const active = i === step;
              const complete = visited.has(i) && !active && !Object.keys(missing(s.key, url, a)).length;
              const Icon = s.icon;
              return (
                <li key={s.key} className="shrink-0">
                  <button
                    type="button"
                    onClick={() => go(i)}
                    aria-current={active ? "step" : undefined}
                    className={cn("flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[12.5px] transition-colors", active ? "bg-accent-soft font-semibold text-accent" : "text-ink-2 hover:bg-surface-2")}
                  >
                    {complete ? <CheckCircle2 className="size-4 shrink-0 text-ok" /> : active ? <Icon className="size-4 shrink-0" /> : <Circle className="size-4 shrink-0 text-muted" />}
                    <span>
                      {i + 1}. {s.label}
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
          {savedAt ? <p className="mt-4 hidden px-2 text-[11px] text-muted md:block">Draft saved {new Date(savedAt).toLocaleString()}</p> : null}
        </nav>

        <div className="min-w-0 p-6 md:p-7">
          <div className="flex items-center justify-between gap-3 border-b border-line pb-4">
            <p className="text-[15px] font-semibold text-ink">Lead Generation onboarding</p>
            <div className="w-36 text-right">
              <p className="text-[12px] font-medium text-ink-2">
                Step {step + 1} of {STEPS.length}
              </p>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-2">
                <div className="h-full rounded-full bg-accent-solid transition-all" style={{ width: `${pct}%` }} />
              </div>
            </div>
          </div>

          <div className="mt-5 mb-6 flex items-center gap-3.5">
            <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent">
              <current.icon className="size-6" />
            </span>
            <div>
              <h2 className="text-[20px] font-bold text-ink">{current.title}</h2>
              <p className="text-[13px] text-ink-2">{current.subtitle}</p>
            </div>
          </div>

          {current.key === "business" ? (
            <div className="grid gap-5 md:grid-cols-2">
              <L label="Website URL" required error={errors.url}>
                <span className="relative block">
                  <Link2 className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
                  <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.yourwebsite.com" className="h-10 pl-9" autoFocus />
                </span>
              </L>
              <L label="Business name" required error={errors.business_name}>
                <Input value={a.business_name ?? ""} onChange={(e) => set({ business_name: e.target.value })} placeholder="Enter business name" className="h-10" />
              </L>
              <L label="What you sell" required error={errors.description} className="md:col-span-2">
                <Textarea rows={3} maxLength={3000} value={a.description ?? ""} onChange={(e) => set({ description: e.target.value })} placeholder="Your product or service in a few lines." />
              </L>
              <L label="Ideal customer" required error={errors.ideal_customer} className="md:col-span-2">
                <Textarea rows={3} maxLength={1000} value={a.ideal_customer ?? ""} onChange={(e) => set({ ideal_customer: e.target.value })} placeholder="Who buys from you: company type, size, location, what they need." />
              </L>
              <L label="Industries you sell to" className="md:col-span-2" hint="Leads in these industries score higher.">
                <ChipEditor values={a.lead_icp_industries ?? []} onChange={(v) => set({ lead_icp_industries: v })} placeholder="Add an industry" />
                <SuggestChips options={INDUSTRIES} values={a.lead_icp_industries ?? []} onAdd={(v) => set({ lead_icp_industries: [...(a.lead_icp_industries ?? []), v] })} />
              </L>
              <L label="Business models you sell to" className="md:col-span-2">
                <div className="flex flex-wrap gap-1.5">
                  {BUSINESS_MODELS.map((m) => {
                    const on = (a.lead_business_models ?? []).includes(m.value);
                    return (
                      <button
                        key={m.value}
                        type="button"
                        className="chip"
                        data-active={on ? "true" : undefined}
                        aria-pressed={on}
                        onClick={() => set({ lead_business_models: on ? (a.lead_business_models ?? []).filter((x) => x !== m.value) : [...(a.lead_business_models ?? []), m.value] })}
                      >
                        {m.label}
                      </button>
                    );
                  })}
                </div>
              </L>
              <L label="Decision-maker roles" className="md:col-span-2" hint="Contacts with these titles are treated as buyers.">
                <ChipEditor values={a.lead_decision_roles ?? []} onChange={(v) => set({ lead_decision_roles: v })} placeholder="e.g. founder, director" />
                <SuggestChips options={ROLES} values={a.lead_decision_roles ?? []} onAdd={(v) => set({ lead_decision_roles: [...(a.lead_decision_roles ?? []), v] })} />
              </L>
            </div>
          ) : null}

          {current.key === "sources" ? (
            <div className="grid gap-5">
              {errors.sources ? <Banner tone="warn" title="One source is needed">{errors.sources}</Banner> : null}
              <L label="Directory / start URLs" hint="Public pages that list businesses. robots.txt and rate limits are respected; only published business contacts are collected.">
                <ChipEditor values={a.lead_start_urls ?? []} onChange={(v) => set({ lead_start_urls: v })} placeholder="https://directory.example.com/clinics" />
              </L>
              <L label="Search queries" hint="News and web searches that surface businesses.">
                <ChipEditor values={a.lead_search_queries ?? []} onChange={(v) => set({ lead_search_queries: v })} placeholder="e.g. dental clinic software" />
              </L>
              <L label="Maps queries" hint="Needs a maps connection (step 5).">
                <ChipEditor values={a.lead_maps_queries ?? []} onChange={(v) => set({ lead_maps_queries: v })} placeholder="e.g. dental clinics in Pune" />
              </L>
              <div className="grid gap-5 md:grid-cols-2">
                <L label="Cities you serve" optional hint="Leads from these cities get a bonus and an owner.">
                  <ChipEditor values={a.cities ?? []} onChange={(v) => set({ cities: v })} placeholder="e.g. Pune" />
                </L>
                <L label="Country / region" hint="Two-letter code, e.g. IN, US, GB.">
                  <Input value={a.lead_region ?? ""} maxLength={8} onChange={(e) => set({ lead_region: e.target.value.toUpperCase() })} className="h-10" placeholder="IN" />
                </L>
              </div>
            </div>
          ) : null}

          {current.key === "scoring" ? (
            <div className="grid gap-5 md:grid-cols-2">
              <L label="Budget threshold" hint="A stated budget at or above this adds points.">
                <Input type="number" min={0} value={a.lead_budget_threshold ?? ""} onChange={(e) => set({ lead_budget_threshold: e.target.value === "" ? undefined : Number(e.target.value) })} className="h-10" />
              </L>
              <L label="Max timeline (days)" hint="Buyers who want to start within this window score higher.">
                <Input type="number" min={0} value={a.lead_max_timeline_days ?? ""} onChange={(e) => set({ lead_max_timeline_days: e.target.value === "" ? undefined : Number(e.target.value) })} className="h-10" />
              </L>
              <L label="High-intent sources" className="md:col-span-2" hint="The source of a form or webhook that signals a ready buyer.">
                <ChipEditor values={a.lead_high_intent_sources ?? []} onChange={(v) => set({ lead_high_intent_sources: v })} placeholder="e.g. apply_form" />
                <SuggestChips options={INTENT_SOURCES} values={a.lead_high_intent_sources ?? []} onAdd={(v) => set({ lead_high_intent_sources: [...(a.lead_high_intent_sources ?? []), v] })} />
              </L>
              <L label="Owner per city" optional className="md:col-span-2" hint="One entry per city, written city: owner. Leads from other cities go to the default owner.">
                <ChipEditor values={a.lead_owners ?? []} onChange={(v) => set({ lead_owners: v })} placeholder="pune: sales-pune@example.com" />
              </L>
              <L label="Default owner" optional>
                <Input value={a.lead_default_owner ?? ""} onChange={(e) => set({ lead_default_owner: e.target.value })} className="h-10" placeholder="sales@example.com" />
              </L>
              <L label="Send to the CRM from">
                <Select value={a.lead_crm_min_category ?? "warm"} onChange={(e) => set({ lead_crm_min_category: e.target.value })} className="h-10">
                  {CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </Select>
              </L>
            </div>
          ) : null}

          {current.key === "outreach" ? (
            <div className="grid gap-5 md:grid-cols-2">
              <L label="Sender name" optional>
                <Input value={a.lead_sender_name ?? ""} onChange={(e) => set({ lead_sender_name: e.target.value })} className="h-10" placeholder="Riya Sharma" />
              </L>
              <L label="Sender email" optional error={errors.lead_sender_email}>
                <Input type="email" value={a.lead_sender_email ?? ""} onChange={(e) => set({ lead_sender_email: e.target.value })} className="h-10" placeholder="riya@yourcompany.com" />
              </L>
              <L label="Sender company" optional>
                <Input value={a.lead_sender_company ?? ""} onChange={(e) => set({ lead_sender_company: e.target.value })} className="h-10" />
              </L>
              <L label="Tone">
                <Select value={a.lead_tone ?? "professional"} onChange={(e) => set({ lead_tone: e.target.value })} className="h-10">
                  {TONES.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </Select>
              </L>
              <L label="Call to action" optional className="md:col-span-2">
                <Input value={a.lead_cta ?? ""} onChange={(e) => set({ lead_cta: e.target.value })} className="h-10" placeholder="Book a call" />
                <SuggestChips options={CTAS} values={a.lead_cta ? [a.lead_cta] : []} onAdd={(v) => set({ lead_cta: v })} />
              </L>
              <L label="Offer" optional className="md:col-span-2" hint="Emails mention only this and the lead's own known details. Nothing is invented.">
                <Textarea rows={3} maxLength={1000} value={a.lead_offer ?? ""} onChange={(e) => set({ lead_offer: e.target.value })} placeholder="What you offer a new lead, e.g. a free workflow audit." />
              </L>
            </div>
          ) : null}

          {current.key === "connections" ? (
            <div className="grid gap-3">
              {connections.isPending ? <Spinner /> : null}
              {CONNECTION_KINDS.map((c) => {
                const have = (connections.data?.items ?? []).filter((x) => x.kind === c.kind);
                const skip = skipped.includes(c.kind);
                return (
                  <div key={c.kind} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line p-3.5">
                    <div className="min-w-0">
                      <p className="flex items-center gap-2 text-[13.5px] font-semibold text-ink">
                        {c.label}
                        {have.length ? <Badge tone="ok">Connected</Badge> : skip ? <Badge>Skipped</Badge> : <Badge>Optional</Badge>}
                      </p>
                      <p className="text-[12px] text-ink-2">{c.hint}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <a href={`/connections?kind=${encodeURIComponent(c.kind)}`} target="_blank" rel="noopener noreferrer">
                        <Button variant="secondary" icon={<ExternalLink className="size-3.5" />}>
                          {have.length ? "Manage" : "Connect"}
                        </Button>
                      </a>
                      {have.length ? null : (
                        <Button variant="ghost" onClick={() => toggleSkip(c.kind)} aria-pressed={skip}>
                          {skip ? "Undo skip" : "Skip"}
                        </Button>
                      )}
                    </div>
                  </div>
                );
              })}
              <p className="text-[12px] text-muted">Connect in a new tab, then pick the connection on each agent&apos;s Customise page. Nothing is sent through a connection until you approve it.</p>
            </div>
          ) : null}

          {current.key === "approvals" ? (
            <div className="grid gap-4">
              <div className="grid gap-3 md:grid-cols-3">
                <Toggle on={a.lead_approve_crm_push !== false} onChange={(v) => set({ lead_approve_crm_push: v })} title="Approve CRM pushes" body="Leads wait for your approval before they are sent to the CRM." />
                <Toggle on={a.lead_approve_notify !== false} onChange={(v) => set({ lead_approve_notify: v })} title="Approve notifications" body="Telegram, Slack and email alerts wait for your approval." />
                <Toggle on={a.lead_approve_outreach !== false} onChange={(v) => set({ lead_approve_outreach: v })} title="Approve outreach" body="Emails, campaigns and proposals to leads wait for your approval." />
              </div>
              <Toggle
                on={Boolean(a.lead_weekly_intel)}
                onChange={(v) => set({ lead_weekly_intel: v })}
                title="Weekly lead intelligence run"
                body="Every week refresh your public sources, scan intent feeds and report. Off by default; you can change it later in the room."
              />
              <p className="flex items-center gap-2 text-[12px] text-muted">
                <SlidersHorizontal className="size-3.5" /> Everything else stays on each agent&apos;s Customise page.
              </p>
              {apply.isError ? (
                <Banner tone="bad" title="Onboarding could not be completed">
                  {errorMessage(apply.error)}
                </Banner>
              ) : null}
            </div>
          ) : null}

          <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
            <Button variant="ghost" icon={<ArrowLeft className="size-4" />} onClick={() => go(step - 1)} disabledReason={step === 0 ? "This is the first step" : null}>
              Back
            </Button>
            <div className="flex items-center gap-2.5">
              {draft.isError ? <span className="text-[12px] text-bad">{errorMessage(draft.error)}</span> : null}
              {draft.isSuccess && !draft.isPending ? <span className="text-[12px] text-ok">Draft saved</span> : null}
              <Button variant="secondary" size="lg" loading={draft.isPending} onClick={() => saveDraft()} disabledReason={manage}>
                Save Draft
              </Button>
              <Button variant="primary" size="lg" loading={apply.isPending} disabledReason={last ? manage : null} onClick={saveAndNext}>
                {last ? "Complete Onboarding" : "Save & Next"}
                {last ? <Check className="size-4" /> : <ArrowRight className="size-4" />}
              </Button>
            </div>
          </div>
        </div>
      </div>
    </Card>
  );
}
