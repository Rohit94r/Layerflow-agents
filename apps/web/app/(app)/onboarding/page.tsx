"use client";

// Customer onboarding: six steps (business, persona, SEO & location, assets, content, publishing). The Client
// Onboarding agent can read the website first and pre-fill what it actually found; the client corrects anything,
// uploads image and blog templates, picks how and where to publish and completes. Answers are saved with the
// business profile and become the agents' settings. "Save Draft" keeps a half-done wizard; nothing is invented.
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  Check,
  CheckCircle2,
  Circle,
  ExternalLink,
  Globe,
  Image as ImageIcon,
  Layers,
  Link2,
  Search,
  Settings2,
  Sparkles,
  Star,
  Users,
  Wand2,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type InputHTMLAttributes, type ReactNode } from "react";
import { LeadWizard } from "@/components/onboarding/lead-wizard";
import { AssetUploader } from "@/components/onboarding/assets";
import { BrandKitPreview, ChipEditor, CopyPromptButton, FixList, MultiChoice, SuggestChips } from "@/components/onboarding/fields";
import { usePermissions } from "@/components/platform/kit";
import { Badge, Banner, Button, Card, Input, Select, Spinner, Textarea, cn } from "@/components/ui";
import { useOnboardingApply, useOnboardingAssets, useOnboardingCatalog, useOnboardingDiscover, useOnboardingDraft } from "@/lib/aentazo-api";
import type { InstallReport, OnboardingAnswers, OnboardingCatalog, OnboardingProposal } from "@/lib/aentazo-types";
import { errorMessage } from "@/lib/api";
import { titleCase } from "@/lib/format";

/* ---------------------------------------------------------------- options */
const SITE_TYPE_TO_PRODUCT: Record<string, string> = {
  saas: "Software / SaaS",
  ecommerce: "Online shop",
  local_business: "Local business / clinic / store",
  education: "College / courses",
  agency: "Agency / services",
  publisher: "Blog / media",
};
const BUSINESS_TYPES = ["B2B", "B2C", "B2B & B2C", "D2C", "Non-profit", "Government / public sector"];
const INDUSTRIES = ["Technology", "Healthcare", "Manufacturing", "Education", "Finance", "Real estate", "Retail", "Hospitality", "Legal", "Marketing"];
const JOB_TITLES = ["CEO / Founder", "CTO", "Marketing Head", "Operations Manager", "HR Manager", "Purchase Manager"];
const MARKETS = ["My city only", "Several cities", "Whole country", "Worldwide"];
const GOALS = ["More leads / enquiries", "More sales", "Rank in my city", "Rank in more cities", "Get cited by AI search", "Fix technical SEO", "Publish blogs regularly", "Beat competitors"];
const CATEGORIES = ["Industry Insights", "Technology", "Case Studies", "Product Updates", "Guides & Tutorials", "Company News", "How-to", "Comparisons", "FAQs"];
const TONES = [
  { value: "professional", label: "Professional & informative" },
  { value: "friendly", label: "Friendly & warm" },
  { value: "conversational", label: "Conversational" },
  { value: "authoritative", label: "Authoritative & expert" },
  { value: "neutral", label: "Neutral & factual" },
];
const LENGTHS = ["600 – 900 words", "900 – 1,200 words", "1,200 – 1,500 words", "1,500 – 2,000 words", "2,000 – 3,000 words"];
const CTAS = ["Book a Demo", "Contact Us", "Learn More", "Get a Quote", "Call Now", "Book an Appointment", "Start Free Trial", "Shop Now"];
const FREQUENCIES = [
  { value: "daily", label: "Daily", unit: "day" },
  { value: "3x a week", label: "3 times a week", unit: "time" },
  { value: "twice a week", label: "Twice a week", unit: "time" },
  { value: "weekly", label: "Weekly", unit: "week" },
  { value: "every two weeks", label: "Every two weeks", unit: "two weeks" },
  { value: "monthly", label: "Monthly", unit: "month" },
];
const PLATFORMS = [
  { value: "wordpress", label: "WordPress" },
  { value: "nextjs", label: "Next.js / custom site (via repo)" },
  { value: "ghost", label: "Ghost" },
  { value: "webhook", label: "Other (webhook)" },
  { value: "later", label: "Decide later" },
];
const LANGUAGES = ["English", "Hindi", "Marathi", "Tamil", "Telugu", "Bengali", "Gujarati", "Kannada", "Spanish", "French", "German", "Portuguese", "Arabic", "Italian", "Dutch", "Japanese"];
const PER_WEEK: Record<string, number> = { daily: 7, "3x a week": 3, "twice a week": 2, weekly: 1, "every two weeks": 0.5, monthly: 0.25 };

/* ---------------------------------------------------------------- steps */
type StepKey = "business" | "persona" | "seo" | "assets" | "content" | "publishing";
const STEPS: { key: StepKey; label: string; title: string; subtitle: string; icon: LucideIcon }[] = [
  { key: "business", label: "Business Overview", title: "Business Overview", subtitle: "Help us understand your business, offerings and market.", icon: Building2 },
  { key: "persona", label: "Target Persona", title: "Target Persona", subtitle: "Help us understand who your ideal customers are.", icon: Users },
  { key: "seo", label: "SEO & Location", title: "SEO & Location", subtitle: "Tell us what keywords to target and where you want to rank.", icon: Search },
  { key: "assets", label: "Assets & Templates", title: "Assets & Templates", subtitle: "Share your preferred pictures and blog templates.", icon: ImageIcon },
  { key: "content", label: "Categories & Content", title: "Categories & Content", subtitle: "Organise your content and define the writing style.", icon: Layers },
  { key: "publishing", label: "Publishing Preferences", title: "Publishing Preferences", subtitle: "Set your publishing schedule and approval workflow.", icon: Settings2 },
];

interface WizardState {
  url: string;
  answers: OnboardingAnswers;
  rooms: string[];
}

const EMPTY: WizardState = {
  url: "",
  answers: { tone: "professional", content_length: "1,200 – 1,500 words", publish_frequency: "weekly", posts_per_period: 2, approve_publish: false, languages: ["English"] },
  rooms: ["seo"],
};

function normaliseUrl(raw: string): string {
  const v = raw.trim();
  if (!v) return "";
  return /^https?:\/\//i.test(v) ? v : `https://${v}`;
}

const blank = (v: unknown) => v === undefined || v === null || (typeof v === "string" && !v.trim()) || (Array.isArray(v) && v.length === 0);

/** What is still missing on a step (required fields only). */
function missing(step: StepKey, s: WizardState): Record<string, string> {
  const a = s.answers;
  const out: Record<string, string> = {};
  if (step === "business") {
    if (!s.url.trim()) out.url = "Enter your website";
    if (blank(a.business_name)) out.business_name = "Enter your business name";
    if (blank(a.description)) out.description = "Describe your business in a few lines";
  }
  if (step === "persona" && blank(a.ideal_customer)) out.ideal_customer = "Describe your ideal customer";
  if (step === "seo") {
    if (blank(a.primary_keywords)) out.primary_keywords = "Add at least one keyword";
    const everywhere = (a.markets ?? []).some((m) => m === "Worldwide" || m === "Whole country");
    if (blank(a.cities) && !everywhere) out.cities = "Add a location, or choose Whole country / Worldwide";
  }
  if (step === "content") {
    if (blank(a.categories)) out.categories = "Add at least one category";
    if (blank(a.tone)) out.tone = "Pick a voice";
  }
  if (step === "publishing") {
    if (blank(a.publish_frequency)) out.publish_frequency = "Pick how often";
    if (!s.rooms.length) out.rooms = "Pick at least one room";
  }
  return out;
}

/* ---------------------------------------------------------------- small pieces */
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

function IconInput({ icon: Icon, ...rest }: { icon: LucideIcon } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <span className="relative block">
      <Icon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
      <Input {...rest} className={cn("h-10 pl-9", rest.className)} />
    </span>
  );
}

function Reports({ reports, catalog, proposal }: { reports: InstallReport[]; catalog?: OnboardingCatalog; proposal: OnboardingProposal | null }) {
  const fixes = proposal?.site_fixes ?? [];
  return (
    <div className="space-y-4">
      <Card className="p-6">
        <div className="flex items-center gap-3">
          <span className="flex size-10 items-center justify-center rounded-full bg-ok text-white">
            <Check className="size-5" strokeWidth={2.6} />
          </span>
          <div>
            <p className="text-[18px] font-semibold text-ink">Onboarding complete</p>
            <p className="text-[13px] text-ink-2">Your answers are now the agents&apos; settings. Open a room and press Run — you can watch every agent work and see what it changed.</p>
          </div>
        </div>
        <div className="mt-5 grid gap-3 md:grid-cols-2">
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
      {fixes.length ? (
        <Card className="p-6">
          <p className="text-[16px] font-semibold text-ink">What to fix on your website</p>
          <p className="mt-1 text-[13px] text-ink-2">We checked the pages we read. Hand this to whoever edits your site — or let your coding agent do it.</p>
          <div className="mt-3 flex flex-wrap gap-2 text-[13px]">
            <Badge tone="bad">{proposal?.fix_summary?.critical ?? 0} critical</Badge>
            <Badge tone="warn">{proposal?.fix_summary?.major ?? 0} major</Badge>
            <Badge>{proposal?.fix_summary?.minor ?? 0} minor</Badge>
          </div>
          <div className="mt-4">
            <CopyPromptButton prompt={proposal?.fix_prompt ?? ""} />
          </div>
          <div className="mt-4">
            <FixList fixes={fixes} />
          </div>
        </Card>
      ) : null}
    </div>
  );
}

/* ---------------------------------------------------------------- page */
function SeoWizard() {
  const perms = usePermissions();
  const discover = useOnboardingDiscover();
  const apply = useOnboardingApply();
  const draft = useOnboardingDraft();
  const catalog = useOnboardingCatalog();
  const assets = useOnboardingAssets();
  const [state, setState] = useState<WizardState>(EMPTY);
  const [step, setStep] = useState(0);
  const [visited, setVisited] = useState<Set<number>>(new Set([0]));
  const [tried, setTried] = useState(false);
  const [proposal, setProposal] = useState<OnboardingProposal | null>(null);
  const [readFor, setReadFor] = useState("");
  const [prefilled, setPrefilled] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);
  const manage = perms.reason("agents.manage");

  const a = state.answers;
  const set = (patch: Partial<OnboardingAnswers>) => setState((s) => ({ ...s, answers: { ...s.answers, ...patch } }));
  const current = STEPS[step];
  const errors = tried ? missing(current.key, state) : {};
  const last = step === STEPS.length - 1;
  const done = Boolean(apply.data);

  // Resume: a saved draft first, then a completed onboarding (to edit it), then the workspace website.
  useEffect(() => {
    if (prefilled || !catalog.data) return;
    setPrefilled(true);
    const d = catalog.data.draft;
    const saved = catalog.data.onboarding;
    if (d) {
      setState((s) => ({ url: d.website || s.url, answers: { ...s.answers, ...d.answers }, rooms: d.rooms?.length ? d.rooms : s.rooms }));
      const at = Math.min(STEPS.length - 1, d.step || 0);
      setStep(at);
      setVisited(new Set(Array.from({ length: at + 1 }, (_, i) => i)));
      setSavedAt(d.saved_at);
    } else if (saved) {
      setState((s) => ({ url: saved.website || s.url, answers: { ...s.answers, ...saved.answers }, rooms: saved.rooms?.includes("seo") ? saved.rooms : s.rooms }));
    } else if (catalog.data.website) {
      setState((s) => ({ ...s, url: catalog.data!.website || "" }));
    }
  }, [catalog.data, prefilled]);

  /** Read the website and fill every empty field with what was found there. */
  const read = () => {
    const target = normaliseUrl(state.url);
    if (!target) return;
    setProposal(null);
    discover.mutate(target, {
      onSuccess: (r) => {
        setReadFor(target);
        if (!r.ok || !r.proposal) return;
        const p = r.proposal;
        setProposal(p);
        const prof = p.profile;
        setState((s) => {
          const ans = s.answers;
          const fill = <T,>(cur: T | undefined, found: T | undefined): T | undefined => (blank(cur) ? found : cur);
          const product = prof?.site_type ? SITE_TYPE_TO_PRODUCT[prof.site_type] : undefined;
          const platform = p.platform && ["wordpress", "nextjs", "ghost"].includes(p.platform) ? p.platform : undefined;
          return {
            ...s,
            answers: {
              ...ans,
              business_name: fill(ans.business_name, p.brand_name || prof?.brand || undefined),
              description: fill(ans.description, prof?.summary || undefined),
              services: fill(ans.services, prof?.offerings?.length ? prof.offerings : undefined),
              product_types: fill(ans.product_types, product ? [product] : undefined),
              ideal_customer: fill(ans.ideal_customer, prof?.audience || undefined),
              cities: fill(ans.cities, p.cities.length ? p.cities.map(titleCase) : undefined),
              markets: fill(ans.markets, prof ? (prof.local ? [p.cities.length > 1 ? "Several cities" : "My city only"] : ["Whole country"]) : undefined),
              platform: fill(ans.platform, platform),
            },
          };
        });
      },
    });
  };

  const saveDraft = (at = step) => {
    if (manage) return;
    draft.mutate({ website: normaliseUrl(state.url), answers: a, rooms: state.rooms, step: at }, { onSuccess: (r) => setSavedAt(r.draft.saved_at) });
  };

  const go = (i: number) => {
    setTried(false);
    setStep(i);
    setVisited((v) => new Set(v).add(i));
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const saveAndNext = () => {
    setTried(true);
    if (Object.keys(missing(current.key, state)).length) return;
    if (last) return complete();
    saveDraft(step + 1);
    go(step + 1);
  };

  const complete = () => {
    // every step must be complete before activation; jump to the first one that is not
    const bad = STEPS.findIndex((s) => Object.keys(missing(s.key, state)).length);
    if (bad >= 0) {
      go(bad);
      setTried(true);
      return;
    }
    const website = normaliseUrl(state.url) || proposal?.website || "";
    const brand = a.business_name || proposal?.profile?.brand || null;
    const profile = proposal?.profile ? { ...proposal.profile, brand } : null;
    const perWeek = Math.max(1, Math.round((a.posts_per_period ?? 1) * (PER_WEEK[a.publish_frequency ?? "weekly"] ?? 1)));
    apply.mutate({
      website,
      cities: (a.cities ?? []).map((c) => c.toLowerCase()),
      courses: proposal?.courses ?? [],
      seed_templates: proposal?.seed_templates ?? [],
      feeds: proposal?.feeds ?? [],
      teams: state.rooms,
      profile,
      answers: { ...a, posts_per_week: perWeek },
    });
  };

  const images = (assets.data?.items ?? []).filter((x) => x.kind === "image_template");
  const blogs = (assets.data?.items ?? []).filter((x) => x.kind === "blog_template");
  const maxFiles = assets.data?.max_per_kind ?? 15;
  const kit = proposal?.brand_kit ?? catalog.data?.brand_kit ?? null;
  const topicSuggestions = [...(proposal?.profile?.topics ?? []), ...(a.services ?? [])];
  const freq = FREQUENCIES.find((f) => f.value === a.publish_frequency) ?? FREQUENCIES[3];
  const pct = Math.round(((step + 1) / STEPS.length) * 100);
  const readFailed = discover.isError || (discover.data && !discover.data.ok);

  return (
    <div className="w-full max-w-6xl">
      {/* header */}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[26px] font-bold tracking-tight text-ink">Customer Onboarding</h1>
          <p className="mt-0.5 text-[13.5px] text-ink-2">A simple 6-step setup so the AI creates SEO content that fits your business, audience and goals.</p>
        </div>
        <span className="inline-flex items-center gap-2 rounded-full bg-accent-soft px-4 py-2 text-[13px] font-medium text-accent">
          <Sparkles className="size-4" /> Onboarding Flow – 6 Steps
        </span>
      </div>

      {done ? (
        <Reports reports={apply.data!.reports} catalog={catalog.data} proposal={proposal} />
      ) : (
        <Card className="overflow-hidden p-0">
          <div className="grid md:grid-cols-[230px_1fr]">
            {/* sidebar */}
            <nav className="border-b border-line bg-surface-2/40 p-4 md:border-r md:border-b-0" aria-label="Onboarding steps">
              <p className="mb-4 flex items-center gap-2 px-2 text-[14px] font-bold text-ink">
                <span className="flex size-7 items-center justify-center rounded-lg bg-accent-solid text-accent-ink">
                  <Sparkles className="size-4" />
                </span>
                AI SEO Agent
              </p>
              <ol className="flex gap-1 overflow-x-auto md:flex-col md:overflow-visible">
                {STEPS.map((s, i) => {
                  const active = i === step;
                  const complete = visited.has(i) && i !== step && !Object.keys(missing(s.key, state)).length;
                  const Icon = s.icon;
                  return (
                    <li key={s.key} className="shrink-0">
                      <button
                        type="button"
                        onClick={() => go(i)}
                        aria-current={active ? "step" : undefined}
                        className={cn(
                          "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[12.5px] transition-colors",
                          active ? "bg-accent-soft font-semibold text-accent" : "text-ink-2 hover:bg-surface-2",
                        )}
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

            {/* main */}
            <div className="min-w-0 p-6 md:p-7">
              <div className="flex items-center justify-between gap-3 border-b border-line pb-4">
                <p className="text-[15px] font-semibold text-ink">Customer Onboarding</p>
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

              {/* 1. business overview */}
              {current.key === "business" ? (
                <div className="grid gap-5 md:grid-cols-2">
                  <L label="Website URL" required error={errors.url}>
                    <div className="flex gap-2">
                      <IconInput icon={Link2} value={state.url} onChange={(e) => setState((s) => ({ ...s, url: e.target.value }))} placeholder="https://www.yourwebsite.com" autoFocus />
                      <Button
                        variant="secondary"
                        icon={<Wand2 className="size-4" />}
                        loading={discover.isPending}
                        onClick={read}
                        disabledReason={manage ?? (!state.url.trim() ? "Enter your website first" : null)}
                        className="h-10 shrink-0"
                      >
                        {readFor && readFor === normaliseUrl(state.url) ? "Read again" : "Auto-fill"}
                      </Button>
                    </div>
                  </L>
                  <L label="Business Name" required error={errors.business_name}>
                    <IconInput icon={Building2} value={a.business_name ?? ""} onChange={(e) => set({ business_name: e.target.value })} placeholder="Enter business name" />
                  </L>
                  {discover.isPending ? (
                    <div className="flex items-center gap-3 rounded-xl border border-line bg-surface-2 p-4 md:col-span-2">
                      <Spinner />
                      <div>
                        <p className="text-[13.5px] font-medium text-ink">Reading your website…</p>
                        <p className="text-[12.5px] text-muted">Sitemap → pages → brand colours and fonts → what to fix. Empty fields are filled from what we find. Small sites take under a minute.</p>
                      </div>
                    </div>
                  ) : readFailed ? (
                    <Banner tone="warn" title="We could not read the site" className="md:col-span-2">
                      {discover.isError ? errorMessage(discover.error) : discover.data?.error ?? "No usable pages were found."} Fill in the fields yourself; the room reads the site again on its first run.
                    </Banner>
                  ) : proposal ? (
                    <Banner tone="ok" title={`Filled in from ${proposal.pages_read} page(s) of your site`} className="md:col-span-2">
                      {proposal.profile?.site_type_label ?? "Website"}
                      {proposal.platform && proposal.platform !== "unknown" ? ` · built with ${titleCase(proposal.platform)}` : ""}. Check every field and correct anything that looks wrong.
                    </Banner>
                  ) : null}
                  <L label="Business Description" required error={errors.description} className="md:col-span-2">
                    <Textarea
                      rows={4}
                      maxLength={3000}
                      value={a.description ?? ""}
                      onChange={(e) => set({ description: e.target.value })}
                      placeholder="Describe your business, what you do, your products/services, and what makes you different."
                    />
                    <p className="mt-1 text-right text-[11.5px] text-muted tabular">{(a.description ?? "").length} / 3,000</p>
                  </L>
                  <L label="Products / Services" hint="Press Enter after each one. Blogs and city pages are built around these.">
                    <ChipEditor values={a.services ?? []} onChange={(v) => set({ services: v })} placeholder="e.g. SEO, CRM, Consulting" />
                  </L>
                  <L label="Unique Value / USP" hint="Writers mention it where it fits.">
                    <IconInput icon={Star} value={a.usp ?? ""} onChange={(e) => set({ usp: e.target.value })} placeholder="Your key differentiator" maxLength={600} />
                  </L>
                </div>
              ) : null}

              {/* 2. target persona */}
              {current.key === "persona" ? (
                <div className="grid gap-5 md:grid-cols-2">
                  <L label="Who is your ideal customer?" required error={errors.ideal_customer} className="md:col-span-2">
                    <Textarea
                      rows={3}
                      maxLength={1000}
                      value={a.ideal_customer ?? ""}
                      onChange={(e) => set({ ideal_customer: e.target.value })}
                      placeholder="Describe your target customer (e.g. industry, company size, age, location, what they need)."
                    />
                  </L>
                  <L label="Target Industries" className="md:col-span-2">
                    <ChipEditor values={a.industries ?? []} onChange={(v) => set({ industries: v })} placeholder="Add an industry" />
                    <SuggestChips options={INDUSTRIES} values={a.industries ?? []} onAdd={(v) => set({ industries: [...(a.industries ?? []), v] })} />
                  </L>
                  <L label="Job Titles / Designations">
                    <ChipEditor values={a.job_titles ?? []} onChange={(v) => set({ job_titles: v })} placeholder="e.g. CTO, Marketing Head" />
                    <SuggestChips options={JOB_TITLES} values={a.job_titles ?? []} onAdd={(v) => set({ job_titles: [...(a.job_titles ?? []), v] })} />
                  </L>
                  <L label="Business Type">
                    <Select value={a.business_type ?? ""} onChange={(e) => set({ business_type: e.target.value })} className="h-10">
                      <option value="">Choose…</option>
                      {BUSINESS_TYPES.map((t) => (
                        <option key={t}>{t}</option>
                      ))}
                    </Select>
                  </L>
                  <L label="Customer Pain Points" hint="Blogs answer these problems first." className="md:col-span-2">
                    <Textarea rows={3} maxLength={1000} value={a.pain_points ?? ""} onChange={(e) => set({ pain_points: e.target.value })} placeholder="What challenges or problems do they face?" />
                  </L>
                </div>
              ) : null}

              {/* 3. SEO & location */}
              {current.key === "seo" ? (
                <div className="grid gap-5">
                  <L label="Primary Keywords" required error={errors.primary_keywords} hint="The searches you most want to be found for. The topic finder searches these first.">
                    <ChipEditor values={a.primary_keywords ?? []} onChange={(v) => set({ primary_keywords: v })} placeholder="e.g. AI SEO agent" />
                    <SuggestChips label="From your site" options={topicSuggestions} values={a.primary_keywords ?? []} onAdd={(v) => set({ primary_keywords: [...(a.primary_keywords ?? []), v] })} />
                  </L>
                  <L label="Secondary / Related Keywords">
                    <ChipEditor values={a.secondary_keywords ?? []} onChange={(v) => set({ secondary_keywords: v })} placeholder="e.g. blog writing, keyword ranking" />
                  </L>
                  <L label="Keywords to Avoid" optional hint="Brand names, restricted terms. Writers never use them and the quality gate blocks them.">
                    <ChipEditor values={a.avoid_keywords ?? []} onChange={(v) => set({ avoid_keywords: v })} placeholder="e.g. competitor brand names" />
                  </L>
                  <div className="grid gap-5 md:grid-cols-2">
                    <L label="Market reach">
                      <MultiChoice options={MARKETS} values={a.markets ?? []} onChange={(v) => set({ markets: v })} allowOther={false} />
                    </L>
                    <L label="Target Locations" required={!(a.markets ?? []).some((m) => m === "Worldwide" || m === "Whole country")} error={errors.cities} hint="Each city gets its own city page (checked against copy-paste doorway pages).">
                      <ChipEditor values={a.cities ?? []} onChange={(v) => set({ cities: v })} placeholder="Add a city or region, e.g. Pune" />
                    </L>
                  </div>
                  <div className="grid gap-5 md:grid-cols-2">
                    <L label="Competitors" optional hint="Their new posts become topic ideas.">
                      <ChipEditor values={a.competitors ?? []} onChange={(v) => set({ competitors: v })} placeholder="https://competitor.com" />
                    </L>
                    <L label="SEO Goals" optional>
                      <MultiChoice options={GOALS} values={a.goals ?? []} onChange={(v) => set({ goals: v })} allowOther={false} />
                    </L>
                  </div>
                </div>
              ) : null}

              {/* 4. assets & templates */}
              {current.key === "assets" ? (
                <div className="space-y-6">
                  <L label={`Image Templates (up to ${maxFiles})`} hint="Branded pictures, banners, infographics, photos of your work. They are used in your blogs first when their file name fits the section — name files clearly (e.g. dental-clinic-reception.jpg).">
                    {assets.isPending ? <Spinner /> : <AssetUploader kind="image_template" items={images} max={maxFiles} disabledReason={manage} />}
                  </L>
                  <L label={`Blog Templates (up to ${maxFiles})`} hint="Sample blogs or layouts you like. The writers follow their structure, depth and voice — they never copy the text.">
                    {assets.isPending ? <Spinner /> : <AssetUploader kind="blog_template" items={blogs} max={maxFiles} disabledReason={manage} />}
                  </L>
                  <div className="rounded-xl border border-line p-4">
                    <p className="mb-3 text-[13px] font-semibold text-ink">Brand kit from your website</p>
                    {kit ? <BrandKitPreview kit={kit} imagesFound={proposal?.images_found} /> : <p className="text-[12.5px] text-muted">Use “Auto-fill” in step 1 to read your colours, fonts, logo and photos. Pictures made for blogs use them.</p>}
                  </div>
                </div>
              ) : null}

              {/* 5. categories & content */}
              {current.key === "content" ? (
                <div className="grid gap-5 md:grid-cols-2">
                  <L label="Blog Categories" required error={errors.categories} className="md:col-span-2">
                    <ChipEditor values={a.categories ?? []} onChange={(v) => set({ categories: v })} placeholder="Add a category" />
                    <SuggestChips options={CATEGORIES} values={a.categories ?? []} onAdd={(v) => set({ categories: [...(a.categories ?? []), v] })} />
                  </L>
                  <L label="Brand Voice / Tone" required error={errors.tone}>
                    <Select value={a.tone ?? ""} onChange={(e) => set({ tone: e.target.value })} className="h-10">
                      {TONES.map((t) => (
                        <option key={t.value} value={t.value}>
                          {t.label}
                        </option>
                      ))}
                    </Select>
                  </L>
                  <L label="Content Length">
                    <Select value={a.content_length ?? ""} onChange={(e) => set({ content_length: e.target.value })} className="h-10">
                      {LENGTHS.map((t) => (
                        <option key={t}>{t}</option>
                      ))}
                    </Select>
                  </L>
                  <L label="Content Restrictions" optional hint="Topics, terms or claims to avoid (e.g. pricing, confidential info)." className="md:col-span-2">
                    <ChipEditor values={a.avoid ?? []} onChange={(v) => set({ avoid: v })} placeholder="e.g. guaranteed results" />
                  </L>
                  <L label="Call to Action (CTA)" hint="Writers end posts with one of these." className="md:col-span-2">
                    <ChipEditor values={a.ctas ?? []} onChange={(v) => set({ ctas: v })} placeholder="Add a CTA" />
                    <SuggestChips options={CTAS} values={a.ctas ?? []} onAdd={(v) => set({ ctas: [...(a.ctas ?? []), v] })} />
                  </L>
                </div>
              ) : null}

              {/* 6. publishing */}
              {current.key === "publishing" ? (
                <div className="grid gap-5 md:grid-cols-2">
                  <L label="Publishing Frequency" required error={errors.publish_frequency}>
                    <Select value={a.publish_frequency ?? ""} onChange={(e) => set({ publish_frequency: e.target.value })} className="h-10">
                      {FREQUENCIES.map((f) => (
                        <option key={f.value} value={f.value}>
                          {f.label}
                        </option>
                      ))}
                    </Select>
                  </L>
                  <L label="No. of Blogs">
                    <Select value={a.posts_per_period ?? 1} onChange={(e) => set({ posts_per_period: Number(e.target.value) })} className="h-10">
                      {[1, 2, 3, 4, 5].map((n) => (
                        <option key={n} value={n}>
                          {n} per {freq.unit}
                        </option>
                      ))}
                    </Select>
                  </L>
                  <L label="Approval Workflow" required className="md:col-span-2">
                    <div className="grid gap-3 sm:grid-cols-2">
                      {[
                        { on: true, title: "Send for Approval", body: "You review and approve each blog before it is published." },
                        { on: false, title: "Auto Publish", body: "The Quality & Fact Gate checks every blog, then it is published automatically." },
                      ].map((o) => {
                        const selected = Boolean(a.approve_publish) === o.on;
                        return (
                          <button
                            key={o.title}
                            type="button"
                            aria-pressed={selected}
                            onClick={() => set({ approve_publish: o.on })}
                            className={cn("flex items-start gap-3 rounded-xl border p-4 text-left transition-colors", selected ? "border-accent bg-accent-soft" : "border-line hover:border-line-strong")}
                          >
                            <span className={cn("mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border", selected ? "border-accent bg-accent-solid text-accent-ink" : "border-line-strong")}>
                              {selected ? <Check className="size-3" strokeWidth={3} /> : null}
                            </span>
                            <span>
                              <span className="block text-[13.5px] font-semibold text-ink">{o.title}</span>
                              <span className="mt-0.5 block text-[12px] text-ink-2">{o.body}</span>
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </L>
                  <L label="Publishing Platform" hint={a.platform && a.platform !== "later" ? "Connect it so finished blogs can be posted. You can do this later too." : "Blogs stay in your workspace until a site is connected."}>
                    <div className="flex gap-2">
                      <Select value={a.platform ?? "later"} onChange={(e) => set({ platform: e.target.value })} className="h-10">
                        {PLATFORMS.map((p) => (
                          <option key={p.value} value={p.value}>
                            {p.label}
                          </option>
                        ))}
                      </Select>
                      {a.platform && a.platform !== "later" ? (
                        <a href={`/connections?kind=${encodeURIComponent(a.platform)}`} target="_blank" rel="noopener noreferrer" className="shrink-0">
                          <Button variant="secondary" className="h-10" icon={<ExternalLink className="size-3.5" />}>
                            Connect
                          </Button>
                        </a>
                      ) : null}
                    </div>
                    {proposal?.suggested_connections.includes("google_search_console") ? (
                      <a href="/connections?kind=google_search_console" target="_blank" rel="noopener noreferrer" className="mt-2 inline-flex items-center gap-1 text-[12.5px] text-accent hover:underline">
                        Also connect Google Search Console (recommended) <ExternalLink className="size-3" />
                      </a>
                    ) : null}
                  </L>
                  <L label="Language">
                    <span className="relative block">
                      <Globe className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
                      <Select value={a.languages?.[0] ?? "English"} onChange={(e) => set({ languages: [e.target.value] })} className="h-10 pl-9">
                        {LANGUAGES.map((l) => (
                          <option key={l}>{l}</option>
                        ))}
                      </Select>
                    </span>
                  </L>
                  <L label="Internal Linking" optional hint="Pages or URLs you want linked from blogs when relevant." className="md:col-span-2">
                    <ChipEditor values={a.internal_links ?? []} onChange={(v) => set({ internal_links: v })} placeholder="https://www.yoursite.com/pricing" />
                  </L>
                  <L label="Agent rooms to switch on" required error={errors.rooms} className="md:col-span-2" hint="Each room installs its agents, empty datasets and workflows. Nothing runs until you press Run.">
                    {catalog.isPending ? (
                      <Spinner />
                    ) : (
                      <div className="grid gap-2.5 md:grid-cols-2">
                        {(catalog.data?.rooms ?? []).map((r) => {
                          const on = state.rooms.includes(r.key);
                          return (
                            <button
                              key={r.key}
                              type="button"
                              aria-pressed={on}
                              onClick={() => setState((s) => ({ ...s, rooms: on ? s.rooms.filter((x) => x !== r.key) : [...s.rooms, r.key] }))}
                              className={cn("flex items-start gap-3 rounded-xl border p-3 text-left", on ? "border-accent/50 bg-accent-soft" : "border-line bg-surface hover:border-line-strong")}
                            >
                              <span className={cn("mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md border", on ? "border-accent bg-accent-solid text-accent-ink" : "border-line-strong bg-surface")}>
                                {on ? <Check className="size-3.5" strokeWidth={3} /> : null}
                              </span>
                              <span className="min-w-0">
                                <span className="flex flex-wrap items-center gap-1.5 text-[13.5px] font-semibold text-ink">
                                  {r.name}
                                  {r.recommended ? <Badge tone="accent">Recommended</Badge> : null}
                                  {r.activated ? <Badge tone="ok">Active</Badge> : null}
                                </span>
                                <span className="mt-0.5 block text-[12px] text-ink-2">{r.tagline}</span>
                              </span>
                            </button>
                          );
                        })}
                        {(catalog.data?.coming_soon ?? []).map((r) => (
                          <div key={r.key} className="flex cursor-not-allowed items-start gap-3 rounded-xl border border-dashed border-line bg-surface-2 p-3 opacity-70" aria-disabled="true">
                            <span className="mt-0.5 size-5 shrink-0 rounded-md border border-line" />
                            <span>
                              <span className="flex items-center gap-1.5 text-[13.5px] font-semibold text-ink-2">
                                {r.name} <Badge>Coming soon</Badge>
                              </span>
                              <span className="mt-0.5 block text-[12px] text-muted">{r.tagline}</span>
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </L>
                  {apply.isError ? (
                    <Banner tone="bad" title="Onboarding could not be completed" className="md:col-span-2">
                      {errorMessage(apply.error)}
                    </Banner>
                  ) : null}
                </div>
              ) : null}

              {/* footer */}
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
                  <Button
                    variant="primary"
                    size="lg"
                    loading={apply.isPending}
                    disabledReason={last ? manage : null}
                    onClick={saveAndNext}
                  >
                    {last ? "Complete Onboarding" : "Save & Next"}
                    {last ? <Check className="size-4" /> : <ArrowRight className="size-4" />}
                  </Button>
                </div>
              </div>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- room selector */
const ONBOARDING_ROOMS = [
  { key: "seo", label: "SEO", hint: "Blogs, city pages, audits and publishing", icon: Search },
  { key: "leads", label: "Lead Generation", hint: "Find, enrich, score and follow up leads", icon: Users },
] as const;

function RoomPicker() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const room = params.get("room") === "leads" ? "leads" : "seo";
  const pick = (key: string) => router.replace(key === "seo" ? pathname : `${pathname}?room=${key}`);
  return (
    <div className="w-full max-w-6xl">
      <div role="tablist" aria-label="Room to set up" className="mb-5 flex flex-wrap gap-2">
        {ONBOARDING_ROOMS.map((r) => (
          <button
            key={r.key}
            type="button"
            role="tab"
            aria-selected={room === r.key}
            onClick={() => pick(r.key)}
            className={cn("flex items-center gap-2.5 rounded-xl border px-4 py-2.5 text-left transition-colors", room === r.key ? "border-accent bg-accent-soft" : "border-line bg-surface hover:border-line-strong")}
          >
            <r.icon className={cn("size-4", room === r.key ? "text-accent" : "text-muted")} />
            <span>
              <span className="block text-[13.5px] font-semibold text-ink">{r.label}</span>
              <span className="block text-[11.5px] text-ink-2">{r.hint}</span>
            </span>
          </button>
        ))}
      </div>
      {room === "leads" ? (
        <div className="w-full max-w-6xl">
          <div className="mb-5">
            <h1 className="text-[26px] font-bold tracking-tight text-ink">Lead Generation Onboarding</h1>
            <p className="mt-0.5 text-[13.5px] text-ink-2">A short 6-step setup for the Lead Generation room. Your SEO room is not changed.</p>
          </div>
          <LeadWizard />
        </div>
      ) : (
        <SeoWizard />
      )}
    </div>
  );
}

export default function OnboardingPage() {
  return (
    <Suspense fallback={<Spinner />}>
      <RoomPicker />
    </Suspense>
  );
}
