// Wire format of the Aentazo harness API (apps/api/aentazo/api/teams.py). Change both together.
// Rooms = teams; each room has primary agents; each primary agent runs as its sub-agent steps.
import type { ConfigField, PipelineRun, RunStatus } from "./platform-types";
import type { ManagedAgent } from "./platform-ops-types";

export type ModelRole = "fast" | "writer" | "embed" | "vision" | "none";
export type SubGroup = "collect" | "plan" | "create" | "optimise" | "deliver";
export type Effect = "none" | "publish" | "code_patch" | "crm_push" | "notify" | "outreach";
export type Accessory = "none" | "glasses" | "headset" | "cap" | "bow" | "antenna" | "beanie" | "visor";

export interface Avatar {
  color: string; // #rrggbb
  accessory: Accessory;
}

export interface Budgets {
  max_model_calls: number;
  max_tokens: number;
  max_tool_calls: number;
  timeout_s: number;
  max_items: number;
}

/** One agent definition (config/agents/*.yaml or config/subagents/*.yaml). */
export interface Manifest {
  key: string;
  name: string;
  team: string;
  kind: "primary" | "subagent";
  description: string;
  plain_language: string; // one sentence a non-technical client understands
  doing: string; // short "what I'm doing" line for the room bubble
  group: SubGroup | null;
  base: string | null; // existing engine it reuses
  runner: string | null;
  contract: string | null;
  inputs: string | null;
  outputs: string | null;
  model: ModelRole;
  prompt_key: string | null; // e.g. "agents/blog_writer" → GET /settings/prompts/{key}
  temperature: number;
  max_tokens: number;
  tools_allowlist: string[];
  budgets: Budgets;
  retry: { attempts: number; backoff_s: number; retryable: string[] };
  approval: Record<string, boolean>; // publish / code_patch / crm_push / notify / audit_only
  on_error: "stop" | "skip" | "retry";
  requires_evidence: boolean;
  client_overridable: string[];
  config: ConfigField[];
  effect: Effect;
  avatar: Avatar;
  sample_input: { text?: string; url?: string; items?: Record<string, unknown>[] } | null;
  version: string;
  order: number;
}

export interface StepSpec {
  use: string; // sub-agent key or "@self" (the primary agent's own step)
  enabled: boolean;
  on_error: "stop" | "skip" | "retry" | null;
  label: string | null;
  config: Record<string, unknown>;
  locked: boolean; // cannot be switched off
}

export interface WorkflowDef {
  key: string;
  name: string;
  description: string;
  trigger: "manual" | "schedule" | "webhook";
  every_minutes: number | null;
  require_approval: boolean;
  steps: { agent?: string; type?: string; label?: string }[];
}

export interface TeamDef {
  key: string;
  name: string;
  order: number;
  tagline: string;
  description: string;
  color: string;
  icon: string; // lucide icon name
  agents: string[];
  compositions: Record<string, StepSpec[]>;
  workflows: WorkflowDef[];
  datasets: { slug: string; name: string; description: string }[];
}

/** GET /registry */
export interface RegistryOut {
  teams: TeamDef[];
  primaries: Manifest[];
  subagents: Manifest[];
  problems: string[];
}

export type CharacterState = "idle" | "working" | "thinking" | "tool" | "waiting" | "done" | "failed" | "off" | "not_installed";

export interface TeamAgentSummary {
  key: string;
  name: string;
  plain_language: string;
  doing: string;
  avatar: Avatar;
  agent_id: string | null; // the workspace's agent row (null = team not activated)
  status: "idle" | "running" | "awaiting_approval" | "failed" | "succeeded" | "not_installed";
  version: number | null;
  model: string | null;
  last_run_at: string | null;
  last_run_status: RunStatus | null;
  steps: number; // enabled sub-steps
}

export interface TeamWorkflowSummary {
  key: string;
  name: string;
  description: string;
  trigger: "manual" | "schedule" | "webhook" | "continuous";
  every_minutes: number | null;
  next_run_at: string | null;
  /** On for unattended work (scheduled or continuous, and enabled). */
  autopilot?: boolean;
  is_autopilot?: boolean;
  pipeline_id: string | null;
  enabled: boolean | null;
  webhook_url: string | null;
  last_run: { id: string; status: RunStatus; created_at: string } | null;
}

/** GET /teams (items) and GET /teams/{key} */
export interface TeamSummary {
  key: string;
  name: string;
  order: number;
  tagline: string;
  description: string;
  color: string;
  icon: string;
  activated: boolean;
  autorun?: AutorunState;
  agents: TeamAgentSummary[];
  workflows: TeamWorkflowSummary[];
  live: { running: number; awaiting_approval: number; runs_7d: number; last_run: { id: string; status: RunStatus; created_at: string; name: string } | null };
}

export interface TeamDetail extends TeamSummary {
  compositions: Record<string, StepSpec[]>;
  manifests: Record<string, Manifest>; // every primary of the room + every sub-agent they use
  datasets: { slug: string; name: string; id: string | null; records: number }[];
}

/** POST /teams/{key}/activate */
export interface InstallReport {
  team: string;
  datasets: { id: string; slug: string; name: string; created: boolean }[];
  agents: { id: string; key: string; name: string; created: boolean }[];
  pipelines: { id: string; key: string; name: string; created: boolean }[];
  skipped: string[];
}

/** A nested sub-step row of a run step (runs[].steps[].substeps). */
export interface SubStepRow {
  path: string; // "2.1"
  key: string;
  name: string;
  doing: string;
  group: SubGroup | "lead" | "";
  effect: Effect;
  self: boolean;
  status: "pending" | "running" | "succeeded" | "failed" | "skipped" | "off" | "awaiting_approval";
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  items_in: number;
  items_out: number;
  tool_calls: number;
  model_calls: number;
  tokens: number;
  attempts: number;
  error: string | null;
  note: string | null;
  avatar: Avatar;
}

export interface BudgetSnapshot {
  limits: Partial<Budgets>;
  used: { model_calls: number; tokens: number; tool_calls: number };
}

/** Run step with the harness extras (the base RunStep fields stay as they are). */
/** One concrete thing a step changed or produced (GET /teams/{key}/live → step.result.changes). */
export type StepChange =
  | { kind: "meta"; title: string; fields: { name: string; value: string }[]; issues: string[] }
  | { kind: "code"; title: string; status: string | null; files: string[]; diff: string; snippet: string; pr_url: string | null; reason: string | null }
  | { kind: "schema"; title: string; types: string[]; json: Record<string, unknown>[]; issues: string[] }
  | { kind: "images"; title: string; images: { url: string; alt: string | null; match: string | null; credit: string | null; license: string | null; slot: string | null }[]; empty: string[] }
  | { kind: "city_page"; title: string; city: string; status: "live" | "needs_fixes" | "planned" | "opportunity"; url: string; score: number | null; fixes: string[]; plan: { title: string; meta_description: string; h1: string; missing: string[] } | null }
  | { kind: "article"; title: string; words: number; excerpt: string };

/** A finished step's output for the room's step-by-step feed. */
export interface StepResult {
  summary: string | null;
  report: string | null; // markdown
  changes: StepChange[];
}

export interface HarnessRunStepExtras {
  result?: StepResult | null;
  side_step?: boolean | null;
  substeps?: SubStepRow[] | null;
  budget?: BudgetSnapshot | null;
  tools_used?: string[] | null;
  model_calls?: number | null;
  tool_calls?: number | null;
  model_tokens?: number | null;
}

/** Execution events include the harness types (substep.*, budget.exceeded, approval.requested, tool.denied, …). */
export interface RoomEvent {
  id: number;
  at: string;
  run_id: string | null;
  step_id: string | null;
  agent_id: string | null;
  agent_name: string | null;
  type: string;
  level: "info" | "warn" | "error";
  message: string;
  data: Record<string, unknown> & { substep?: string; subagent?: string; subagent_name?: string; tool?: string; model?: string };
}

/** GET /teams/{key}/live?run_id= */
export interface RoomLive {
  team: string;
  run: (PipelineRun & { steps: (PipelineRun["steps"][number] & HarnessRunStepExtras)[] }) | null;
  events: RoomEvent[]; // oldest → newest, last 80 of that run
  pending_approval: boolean;
}

/** GET /registry/agents/{key} */
export interface AgentDetail {
  manifest: Manifest;
  team: TeamDef | null;
  composition: StepSpec[];
  subagents: Record<string, Manifest>;
  agent: ManagedAgent | null; // the workspace's configured agent (null = team not activated)
  config_schema: ConfigField[]; // manifest rules + harness settings (switched-off steps, blocked tools, approvals, budgets)
  prompt_keys: string[]; // prompts this agent and its sub-agents use (versioned per workspace)
}

export interface KeywordRow {
  keyword: string;
  city: string | null;
  course: string | null;
  intent: string | null;
  cluster_id: string | null;
  target_url: string | null;
  priority: number | null;
  source: string | null;
  needs_data: boolean | null;
}

export interface PagePlanRow {
  cluster_id: string;
  primary_keyword: string;
  city: string | null;
  course: string | null;
  target_url: string | null;
  page_type: string | null;
  keywords: string[];
  priority: number | null;
  needs_data: boolean | null;
  local_fields: string[];
  missing_fields: string[];
  canonical: string | null;
  parent_url: string | null;
}

/** GET /keyword-map */
export interface KeywordMapOut {
  dataset_id: string | null;
  page_plan_dataset_id: string | null;
  items: KeywordRow[];
  page_plan: PagePlanRow[];
  stats: { keywords: number; clusters: number; needs_data: number; cities: number; intents: Record<string, number> };
}

export interface LeadRow {
  lead_id: string;
  name: string | null;
  company: string | null;
  email: string | null;
  phone: string | null;
  city: string | null;
  course: string | null;
  budget: number | null;
  timeline_days: number | null;
  source: string | null;
  source_url: string | null;
  captured_at: string | null;
  score: number | null;
  category: "hot" | "warm" | "cold" | string | null;
  owner: string | null;
  reason: string | null;
  score_breakdown: string[];
  status: string | null;
  crm_status: string | null;
  email_status?: string | null; // valid_mx | no_mx | invalid_syntax | ... (needs GET /leads to expose it)
  evidence?: string | null; // the public snippet the lead was found in
}

/** GET /leads */
export interface LeadsOut {
  dataset_id: string | null;
  items: LeadRow[];
  stats: { total: number; hot: number; warm: number; cold: number };
}

export interface OnboardingProposal {
  website: string;
  domain: string | null;
  brand_name: string | null;
  brand_voice: string | null;
  cities: string[];
  courses: string[];
  seed_templates: string[];
  feeds: string[];
  sitemaps: string[];
  platform: string | null; // "wordpress" | "nextjs" | "unknown"
  suggested_connections: string[];
  dataset_fields: string[];
  schedule: string | null;
  pages_read: number;
  evidence: { field: string; found_on: string; value: string }[]; // where each proposal came from
  profile?: BusinessProfile | null;
  brand_kit?: BrandKit | null;
  images_found?: number;
  site_fixes?: SiteFix[];
  fix_summary?: { pages: number; critical: number; major: number; minor: number };
  fix_prompt?: string; // paste into the client's own coding agent
}

/** Colours, fonts, logo and contact details read from the client's site (seo/brand.py). */
export interface BrandKit {
  name: string | null;
  colors: { primary: string | null; secondary: string | null; palette: string[]; text_on_primary: string | null; evidence: { value: string; found_on: string; why: string }[] };
  fonts: { heading: string | null; body: string | null; google_fonts: string[]; all: string[] };
  logo: { url: string | null; found_on: string | null; why: string };
  contacts: {
    emails: { value: string; found_on: string }[];
    phones: { value: string; found_on: string }[];
    socials: Record<string, string>;
    address: (Record<string, string> & { found_on?: string; text?: string }) | null;
    geo: { latitude: number; longitude: number } | null;
  };
}

export interface SiteFix {
  url: string;
  title: string | null;
  findings: { check: string; label: string; severity: "critical" | "major" | "minor"; evidence: string; fix: string }[];
}

/** The onboarding questionnaire (all optional; saved with the business profile and turned into agent settings). */
export interface OnboardingAnswers {
  // 1. business overview
  business_name?: string;
  description?: string;
  services?: string[];
  usp?: string;
  product_types?: string[];
  // 2. target persona
  ideal_customer?: string;
  industries?: string[];
  job_titles?: string[];
  business_type?: string;
  pain_points?: string;
  audiences?: string[];
  // 3. SEO & location
  primary_keywords?: string[];
  secondary_keywords?: string[];
  avoid_keywords?: string[];
  cities?: string[];
  markets?: string[];
  competitors?: string[];
  goals?: string[];
  // 5. categories & content
  categories?: string[];
  tone?: string;
  content_length?: string;
  avoid?: string[];
  ctas?: string[];
  // 6. publishing
  publish_frequency?: string;
  posts_per_period?: number;
  posts_per_week?: number;
  approve_publish?: boolean;
  platform?: string;
  languages?: string[];
  internal_links?: string[];
  connections_skipped?: string[];
  notes?: string;
  // Lead Generation onboarding (namespaced: only used by the leads room)
  lead_icp_industries?: string[];
  lead_business_models?: string[];
  lead_decision_roles?: string[];
  lead_start_urls?: string[];
  lead_search_queries?: string[];
  lead_maps_queries?: string[];
  lead_region?: string;
  lead_budget_threshold?: number;
  lead_high_intent_sources?: string[];
  lead_max_timeline_days?: number;
  lead_owners?: string[];
  lead_default_owner?: string;
  lead_crm_min_category?: string;
  lead_sender_name?: string;
  lead_sender_email?: string;
  lead_sender_company?: string;
  lead_tone?: string;
  lead_cta?: string;
  lead_offer?: string;
  lead_approve_crm_push?: boolean;
  lead_approve_notify?: boolean;
  lead_approve_outreach?: boolean;
  lead_weekly_intel?: boolean;
}

/** A file uploaded at onboarding (GET/POST /onboarding/assets). */
export interface WorkspaceAsset {
  id: string;
  kind: "image_template" | "blog_template";
  filename: string;
  content_type: string;
  size: number;
  created_at: string | null;
  url?: string;
  width?: number | null;
  height?: number | null;
  title?: string | null;
  words?: number | null;
  headings?: string[];
}

export interface OnboardingDraft {
  answers: OnboardingAnswers;
  website: string;
  rooms: string[];
  step: number;
  saved_at: string;
}

/** GET /onboarding/catalog */
export interface OnboardingCatalog {
  rooms: { key: string; name: string; tagline: string; color: string; icon: string; activated: boolean; agents: number; recommended: boolean }[];
  coming_soon: { key: string; name: string; tagline: string }[];
  onboarding: { answers: OnboardingAnswers; rooms: string[]; website: string; completed_at: string; completed?: Record<string, string> } | null;
  draft: OnboardingDraft | null;
  draft_leads: OnboardingDraft | null;
  website: string | null;
  brand_kit: BrandKit | null;
  answers: OnboardingAnswers;
}

/** GET /teams/{key}/fix-prompt */
export interface FixPromptOut {
  prompt: string;
  summary: { pages: number; critical: number; major: number; minor: number; city_pages: number };
  pages: SiteFix[];
}

/** What the business is and which SEO features fit it (seo/profile.py). Saved in the workspace; every agent reads it. */
export interface BusinessProfile {
  website: string;
  brand: string | null;
  site_type: "education" | "local_business" | "saas" | "ecommerce" | "agency" | "publisher" | "general";
  site_type_label: string;
  local: boolean;
  summary: string;
  audience: string;
  offerings: string[];
  topics: string[];
  features: Record<string, { on: boolean; why: string }>;
}

/** POST /onboarding/discover */
export interface OnboardingDiscoverOut {
  ok: boolean;
  error: string | null;
  proposal: OnboardingProposal | null;
  logs: { at: string; level: string; message: string }[];
}

/** POST /onboarding/apply */
export interface OnboardingApplyIn {
  website: string;
  cities: string[];
  courses: string[];
  seed_templates: string[];
  feeds: string[];
  teams: string[]; // e.g. ["seo", "leads"]
  room?: "seo" | "leads"; // the wizard that sent this; "leads" alone installs only the Lead Generation room
  profile?: BusinessProfile | null;
  answers?: OnboardingAnswers | null;
}

export interface OnboardingApplyOut {
  reports: InstallReport[];
}

/** POST /teams/{key}/auto-setup: a room configured from the workspace's own website. */
export interface AutoSetupOut {
  status: "ready" | "configured" | "partial" | "no_website" | "failed";
  message: string;
  website?: string | null;
  found?: { pages_read: number; cities: number; courses: number; templates: number; feeds: number };
  missing?: string[];
  profile?: BusinessProfile | null;
}

/** GET /teams/{key}/results: everything a room produced, from real rows. */
export interface ResultsTable {
  slug: string;
  name: string;
  dataset_id: string | null;
  columns: { key: string; label: string }[];
  rows: Record<string, string | number | boolean | null>[];
}
export interface ResultsArticle {
  id: string; title: string; slug: string; status: string; summary: string; title_tag: string; meta_description: string;
  tags: string[]; images: number; quality_score: number | null; quality_flags: string[]; quality_problems: string[]; source_url: string | null;
  live_url: string | null; words: number; body: string; article_type: string; citability: number | null;
  editorial: { information_gain?: string[]; internal_link_ideas?: string[]; title_options?: { title: string; score: number; angle: string }[]; citability?: { score: number; missing: string[] }; polish?: Record<string, number> }; created_at: string | null; published_at: string | null;
}
export interface ResultsReport {
  agent: string | null; kind: string | null; status: string | null; duration_ms: number | null; items_out: number | null;
  error: string | null; report: string | null; model_calls: number | null; tool_calls: number | null;
}
export interface TeamResults {
  team: string;
  run: { id: string; status: string; created_at: string; name?: string } | null;
  reports: ResultsReport[];
  tables: ResultsTable[];
  articles: ResultsArticle[];
  counts: Record<string, number>;
}

/** POST /teams/{key}/autopilot */
export interface AutopilotIn {
  enabled: boolean;
  mode?: "continuous" | "schedule";
  every_minutes?: number;
  workflows?: string[];
}

export type ChangeState =
  | "draft" | "awaiting_approval" | "held" | "approved" | "manual" | "published" | "verified" | "live_mismatch"
  | "failed" | "rejected" | "done";

/** One thing the room added to or changed on the website (GET /teams/{key}/changes). */
export interface SiteChange {
  id: string;
  kind: "article" | "code_patch" | "indexnow" | "publish" | "notify" | "crm_push";
  title: string;
  state: ChangeState;
  reason: string | null;
  url: string | null;
  target: string | null;
  run_id: string | null;
  content_id: string | null;
  at: string | null;
  by?: string | null;
  /** Articles: when it was posted to the website (null = not posted) and when it was written. */
  posted_at?: string | null;
  created_at?: string | null;
  /** Articles: the cover image and a short summary. */
  image?: string | null;
  summary?: string | null;
  detail: Record<string, unknown> & {
    title_tag?: string | null;
    meta_description?: string | null;
    slug?: string;
    words?: number;
    images?: number;
    quality?: number | null;
    destinations?: { name: string | null; status: string | null; url: string | null; error: string | null; at?: string | null }[];
  };
}

export interface SiteChangesOut {
  team: string;
  items: SiteChange[];
  counts: Partial<Record<ChangeState, number>>;
  /** When the room's blog workflow runs next (null = no schedule switched on). */
  schedule?: { workflow: string; pipeline_id: string; next_post_at: string | null; every_minutes: number | null } | null;
}

/** GET /ops/fleet: what is working right now. */
export interface FleetOut {
  runs: {
    id: string; name: string; status: RunStatus; trigger: string; created_at: string | null; started_at: string | null;
    step: string | null; progress: [number, number]; cancel_requested: boolean;
  }[];
  counts: { queued: number; running: number; awaiting_approval: number };
  workers: { id: string; last_seen: string | null; running: number; model_lanes: number | null; io_lanes: number | null;
    model_inflight: { limit?: number; inflight?: number } }[];
  capacity: { model_lanes: number; agent_parallelism: number; model_max_inflight: number | null; fetch_concurrency: number };
  model: { provider: string; loaded: { name: string; size_mb: number; vram_mb: number; expires_at: string | null }[]; writer: string;
    fast: string; calls_1h: number; tokens_1h: number; tokens_per_s: number | null };
  advice: string[];
}

/** GET/PUT /teams/{key}/settings: the room's few plain settings. */
export interface QuickSetting extends ConfigField {
  value: unknown;
  /** Agents this one value is applied to. */
  agents: string[];
}

export interface QuickSettingsOut {
  team: string;
  activated?: boolean;
  changed?: string[];
  fields: QuickSetting[];
}

/** GET /teams/{key}/report: what the room did in its latest finished run, in plain words. */
export interface RoomReport {
  team: string;
  run: { id: string; name: string | null; status: string; started_at: string | null; finished_at: string | null; error: string | null } | null;
  steps: { name: string; agent: string | null; status: string; items: number; summary: string | null; error: string | null }[];
  articles: SiteChange[];
  report: string | null;
}

/** GET/PUT /teams/{key}/autorun: the one switch that keeps a room working by itself. */
export interface AutorunState {
  team: string;
  activated: boolean;
  workflow: { key: string; name: string; pipeline_id: string | null } | null;
  enabled: boolean;
  every_minutes: number;
  next_run_at: string | null;
  running: null | "queued" | "running" | "awaiting_approval";
  last_run: { run_id: string; status: string; finished_at: string | null; items_out: number; content_created: number; summary: string | null; error: string | null } | null;
  failures: number;
  paused_reason: string | null;
  needs_setup: string | null;
  auto_send: boolean;
  min_every_minutes: number;
  interval_options: number[];
}
export interface AutorunIn {
  enabled?: boolean;
  every_minutes?: number;
  auto_send?: boolean;
}
