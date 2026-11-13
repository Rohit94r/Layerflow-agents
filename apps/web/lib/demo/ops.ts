// Wave-2 demo endpoints (catalogue, agent lifecycle + live events, workflow v2 steps, packages, members, usage,
// audit, notifications, deliveries, platform health, plans, register). Built on top of the platform mock: it calls
// handlePlatform for the underlying data so runs, agents and content stay consistent across pages.
import type {
  AgentsOverview,
  AgentExecution,
  AgentLifecycle,
  AgentOutputs,
  AgentVersion,
  AuditEvent,
  CatalogAgent,
  ExecutionEvent,
  ExecutionEventType,
  InviteResult,
  ManagedAgent,
  Member,
  NotificationItem,
  PackageInstallResult,
  Permission,
  Plan,
  PlanKey,
  PlatformHealth,
  Role,
  StepOptions,
  ToolInfo,
  WebhookDelivery,
  WorkflowPackage,
  WorkspaceUsage,
} from "../platform-ops-types";
import type {
  Agent,
  AgentKind,
  AgentTestResult,
  AgentType,
  Blueprint,
  ConfigField,
  Connection,
  ConnectionKind,
  ContentItem,
  Paged,
  Pipeline,
  PipelineRun,
  RunStep,
  Workspace,
} from "../platform-types";
import type { Me } from "../types";
import { AGENT_TYPES, CONNECTION_KINDS } from "./catalog";
import { DemoError, UNHANDLED, daysAgo, hoursAgo, minutesAgo, minutesFromNow, seeded, uid, type DemoHandler, type DemoMethod, type DemoRequest } from "./core";
import { DEMO_OWNER_ID } from "./newsroom";
import { DEMO_DEFAULT_WORKSPACE, demoWorkspace, demoWorkspaceLites, handlePlatform } from "./platform";

/* ------------------------------------------------------------------ */
/* Catalogue extensions: wave-2 agent kinds + connection kinds          */
/* ------------------------------------------------------------------ */

const model = (def: "fast" | "writer"): ConfigField => ({
  key: "model",
  label: "Model",
  type: "model",
  default: def,
  options: [
    { value: "fast", label: "Fast (qwen2.5:7b)" },
    { value: "writer", label: "Writer (qwen2.5:14b)" },
  ],
});

const WAVE2_TYPES: AgentType[] = [
  {
    kind: "researcher",
    name: "Researcher",
    description: "Searches the web for a question or topic and builds an evidence pack with cited sources.",
    category: "collect",
    icon: "BookOpenText",
    uses_model: true,
    default_model: "writer",
    inputs: "A question, topic or items",
    outputs: "Evidence pack items with sources",
    config_schema: [
      { key: "question", label: "Research question", type: "textarea", required: true, default: "What changed this week in Indian equity markets and why?" },
      { key: "max_sources", label: "Max sources", type: "number", default: 8, min: 2, max: 25 },
      { key: "trusted_domains", label: "Prefer these domains", type: "string_list", default: [] },
      model("writer"),
    ],
  },
  {
    kind: "fact_checker",
    name: "Fact checker",
    description: "Verifies every claim and number against the item's sources and flags anything unsupported.",
    category: "quality",
    icon: "BadgeCheck",
    uses_model: true,
    default_model: "fast",
    inputs: "Items with text and sources",
    outputs: "Items with verified / unsupported / contradicted flags",
    config_schema: [
      { key: "strictness", label: "Strictness", type: "select", default: "balanced", options: [{ value: "lenient", label: "Lenient" }, { value: "balanced", label: "Balanced" }, { value: "strict", label: "Strict (drop on any unsupported number)" }] },
      { key: "drop_unsupported", label: "Drop items with unsupported claims", type: "boolean", default: false },
      model("fast"),
    ],
  },
  {
    kind: "site_auditor",
    name: "Site auditor",
    description: "Crawls a website and reports missing meta tags, titles, H1s, canonicals, OG tags, JSON-LD and broken links.",
    category: "quality",
    icon: "ScanSearch",
    uses_model: false,
    default_model: null,
    inputs: "A site URL",
    outputs: "SEO report (markdown) + one item per issue",
    config_schema: [
      { key: "site_url", label: "Site URL", type: "text", required: true, placeholder: "https://example.com", default: "" },
      { key: "max_pages", label: "Max pages", type: "number", default: 25, min: 1, max: 500 },
      { key: "checks", label: "Checks", type: "multiselect", default: ["meta", "titles", "h1", "canonical", "og", "jsonld", "links"], options: ["meta", "titles", "h1", "canonical", "og", "jsonld", "links"].map((v) => ({ value: v, label: v.toUpperCase() })) },
    ],
  },
  {
    kind: "image_finder",
    name: "Image finder",
    description: "Finds a permitted lead image for each item (og:image, page images) with credit and dimensions.",
    category: "collect",
    icon: "Image",
    uses_model: false,
    default_model: null,
    inputs: "Items with URLs",
    outputs: "Items with image_url + credit",
    config_schema: [
      { key: "min_width", label: "Minimum width (px)", type: "number", default: 1000, min: 200, max: 4000 },
      { key: "require_credit", label: "Only images with a credit line", type: "boolean", default: true },
    ],
  },
  {
    kind: "change_detector",
    name: "Change detector",
    description: "Compares incoming items with a dataset and keeps only what is new or changed, with field diffs.",
    category: "data",
    icon: "GitCompareArrows",
    uses_model: false,
    default_model: null,
    inputs: "Items with data fields",
    outputs: "New / changed items with diffs",
    config_schema: [
      { key: "dataset", label: "Compare with dataset", type: "dataset", required: true, default: null },
      { key: "watch_fields", label: "Fields to watch", type: "string_list", default: [] },
      { key: "emit_unchanged", label: "Also pass unchanged items", type: "boolean", default: false },
    ],
  },
  {
    kind: "http_action",
    name: "HTTP action",
    description: "Calls an allowlisted REST API connection (CRM, Sheets, internal API) with templated JSON.",
    category: "deliver",
    icon: "Webhook",
    uses_model: false,
    default_model: null,
    inputs: "Items",
    outputs: "API responses",
    config_schema: [
      { key: "connections", label: "REST connection", type: "connections", default: [] },
      { key: "method", label: "Method", type: "select", default: "POST", options: ["POST", "PUT", "PATCH"].map((v) => ({ value: v, label: v })) },
      { key: "path", label: "Path", type: "text", default: "/leads" },
      { key: "body_template", label: "Body template (JSON)", type: "textarea", default: '{ "title": "{title}", "url": "{url}" }' },
    ],
  },
  {
    kind: "notifier",
    name: "Notifier",
    description: "Sends a message or digest to Telegram, Slack, Discord, email or a webhook.",
    category: "deliver",
    icon: "BellRing",
    uses_model: false,
    default_model: null,
    inputs: "Items or a run summary",
    outputs: "Delivery receipts",
    config_schema: [
      { key: "connections", label: "Send to", type: "connections", default: [] },
      { key: "mode", label: "Mode", type: "select", default: "digest", options: [{ value: "digest", label: "One digest per run" }, { value: "each", label: "One message per item" }] },
      { key: "template", label: "Message template", type: "textarea", default: "{count} new items:\n{list}" },
    ],
  },
  {
    kind: "report_builder",
    name: "Report builder",
    description: "Summarises items or a run's output into a markdown report saved as content.",
    category: "create",
    icon: "FileBarChart",
    uses_model: true,
    default_model: "writer",
    inputs: "Items",
    outputs: "A markdown report",
    config_schema: [
      { key: "title", label: "Report title", type: "text", default: "Weekly report" },
      { key: "sections", label: "Sections", type: "string_list", default: ["Summary", "Highlights", "Risks", "Next steps"] },
      model("writer"),
    ],
  },
];

for (const t of WAVE2_TYPES) if (!AGENT_TYPES.some((x) => x.kind === t.kind)) AGENT_TYPES.push(t);

const WAVE2_CONN = [
  { kind: "slack", name: "Slack", description: "Posts messages through an incoming webhook.", icon: "Hash", auto_publish: true, fields: [{ key: "webhook_url", label: "Incoming webhook URL", type: "text", required: true, secret: true }], docs: "docs/integrations/slack.md" },
  { kind: "discord", name: "Discord", description: "Posts to a channel through a Discord webhook.", icon: "MessageCircle", auto_publish: true, fields: [{ key: "webhook_url", label: "Webhook URL", type: "text", required: true, secret: true }], docs: "docs/integrations/discord.md" },
  {
    kind: "email_smtp",
    name: "Email (SMTP)",
    description: "Sends digests and alerts from your own mail server.",
    icon: "Mail",
    auto_publish: true,
    fields: [
      { key: "host", label: "SMTP host", type: "text", required: true, placeholder: "smtp.example.com" },
      { key: "port", label: "Port", type: "number", default: 587 },
      { key: "username", label: "Username", type: "text", required: true },
      { key: "password", label: "Password", type: "text", required: true, secret: true },
      { key: "from", label: "From address", type: "text", required: true, placeholder: "alerts@example.com" },
      { key: "to", label: "Recipients", type: "string_list", default: [] },
    ],
    docs: "docs/integrations/email.md",
  },
  {
    kind: "rest_api",
    name: "REST API",
    description: "Any HTTPS API (CRM, Google Sheets via Apps Script, internal services). The host is allowlisted.",
    icon: "Braces",
    auto_publish: true,
    fields: [
      { key: "base_url", label: "Base URL", type: "text", required: true, placeholder: "https://api.example.com" },
      { key: "auth_header", label: "Auth header name", type: "text", default: "Authorization" },
      { key: "auth_value", label: "Auth header value", type: "text", secret: true },
    ],
    docs: "docs/integrations/rest-api.md",
  },
] as (typeof CONNECTION_KINDS)[number][];
for (const c of WAVE2_CONN) if (!CONNECTION_KINDS.some((x) => x.kind === c.kind)) CONNECTION_KINDS.push(c);

/* ------------------------------------------------------------------ */
/* Static catalogue data                                                */
/* ------------------------------------------------------------------ */

const PLANS: Plan[] = [
  { key: "free", name: "Free", price_inr_month: 0, description: "Try LayerFlow with a few free agents.", limits: { agents: 3, runs_per_day: 20, concurrent_runs: 1, records: 500, api_calls_per_day: 500, members: 2, premium_agents: false } },
  { key: "starter", name: "Starter", price_inr_month: 2499, description: "For a single site with daily automations.", limits: { agents: 8, runs_per_day: 100, concurrent_runs: 2, records: 5000, api_calls_per_day: 5000, members: 5, premium_agents: false } },
  { key: "pro", name: "Pro", price_inr_month: 7999, description: "Premium agents, more runs and a bigger team.", limits: { agents: 25, runs_per_day: 500, concurrent_runs: 4, records: 50000, api_calls_per_day: 50000, members: 15, premium_agents: true } },
  { key: "business", name: "Business", price_inr_month: 19999, description: "High volume, many sites, priority queue.", limits: { agents: 100, runs_per_day: 2500, concurrent_runs: 10, records: 500000, api_calls_per_day: 250000, members: 50, premium_agents: true } },
  { key: "enterprise", name: "Enterprise", price_inr_month: null, description: "Custom limits, SSO and dedicated workers.", limits: { agents: -1, runs_per_day: -1, concurrent_runs: 25, records: -1, api_calls_per_day: -1, members: -1, premium_agents: true } },
];
const planOf = (k: PlanKey) => PLANS.find((p) => p.key === k) ?? PLANS[0];

type Tier = CatalogAgent["pricing"]["tier"];
const C = (
  key: string,
  name: string,
  kind: AgentKind,
  category: CatalogAgent["category"],
  tier: Tier,
  tagline: string,
  description: string,
  capabilities: string[],
  integrations: ConnectionKind[],
  required: string[],
  examples: string[],
  extra: Partial<CatalogAgent> = {},
): Omit<CatalogAgent, "entitled" | "activated_agent_ids" | "kind_category" | "icon" | "tools"> & { preset?: Record<string, unknown> } => ({
  key,
  name,
  kind,
  category,
  tagline,
  description,
  capabilities,
  integrations,
  required_config: required,
  example_workflows: examples,
  pricing: { tier, price_inr_month: tier === "free" ? 0 : tier === "pro" ? 999 : null, note: tier === "enterprise" ? "Talk to us" : tier === "pro" ? "Included in Pro and above" : null },
  availability: "available",
  version: "1.2.0",
  docs: `docs/agents/${key}.md`,
  ...extra,
});

const CATALOG = [
  C("news_discovery", "News Discovery", "news_monitor", "research", "free", "Fresh stories on your beat, every hour.", "Watches RSS feeds, Google News and GDELT for your keywords and hands over deduplicated, scored stories.", ["Keyword & topic tracking", "Source weighting", "Duplicate clustering"], [], ["keywords"], ["News → rewrite → publish", "Morning market brief"]),
  C("web_scraper", "Web Scraper", "web_scraper", "data", "free", "Turn any website into structured items.", "Crawls pages, RSS feeds and sitemaps and extracts the fields you define with CSS selectors or AI extraction.", ["AI field extraction", "CSS selectors", "Sitemap & RSS crawling"], [], ["sources"], ["Hackathon listings", "Price watch"]),
  C("research_analyst", "Research Analyst", "researcher", "research", "pro", "Answers a question with cited evidence.", "Searches the web, reads the best sources and returns an evidence pack with quotes, numbers and citations.", ["Web search", "Source ranking", "Citations"], [], ["question"], ["Weekly competitor brief", "Deep-dive drafts"]),
  C("content_writer", "Content Writer", "persona_rewriter", "content", "free", "Rewrites anything in your brand voice.", "Turns raw items into publish-ready copy in your persona, tone and length.", ["Persona & tone", "Length control", "House style"], [], ["persona"], ["News → rewrite → publish"]),
  C("multi_format", "Multi-format Creator", "multi_format", "content", "pro", "One story, every channel.", "Creates an article, LinkedIn post, X thread, Instagram caption, newsletter and video script from one item.", ["9 formats", "Character limits", "Hashtags"], ["linkedin", "x"], ["formats"], ["Social repurposing"]),
  C("seo_optimizer", "SEO Optimizer", "seo_optimizer", "seo", "free", "Titles, meta, slugs and JSON-LD.", "Adds search-ready title tags, meta descriptions, keywords and structured data to every piece of content.", ["Title & meta", "Keywords", "JSON-LD"], [], [], ["Blog autopilot"]),
  C("seo_auditor", "SEO Site Auditor", "site_auditor", "seo", "pro", "Finds what's hurting your rankings.", "Crawls your website and reports missing meta descriptions, duplicate titles, H1 problems, canonicals, OG tags, JSON-LD and broken links.", ["Technical SEO crawl", "On-page checks", "Markdown report"], [], ["site_url"], ["Weekly site health report"]),
  C("fact_checker", "Fact Checker", "fact_checker", "content", "pro", "Every number checked against its source.", "Verifies claims and figures against the item's sources and flags or drops anything unsupported.", ["Claim extraction", "Source grounding", "Auto-drop"], [], [], ["News → fact-check → publish"]),
  C("quality_gate", "Quality Gate", "quality_gate", "operations", "free", "Stops bad content before it ships.", "Checks length, banned phrases, duplicates and grounding, then passes, flags or drops each item.", ["Banned phrases", "Duplicate check", "Length rules"], [], [], ["Any publishing workflow"]),
  C("image_finder", "Image Finder", "image_finder", "content", "free", "Lead images with credits.", "Finds a permitted lead image for each item with credit and dimensions.", ["og:image discovery", "Credit lines", "Size filter"], [], [], ["Blog autopilot"]),
  C("data_cleaner", "Data Cleaner", "data_transform", "data", "free", "Filter, dedupe, sort and categorise.", "Cleans incoming items: removes duplicates, keeps what matches your rules, sorts, limits and AI-categorises.", ["Dedupe", "Rule filters", "AI categories"], [], [], ["Hackathon listings"]),
  C("dataset_builder", "Dataset Builder", "dataset_builder", "data", "free", "Scrape structured records into a dataset.", "Keeps a dataset fresh by upserting scraped or incoming records on a key field.", ["Upsert by key", "Field typing", "Public API"], [], ["dataset"], ["College portal", "IPO tracker"]),
  C("change_detector", "Change Detector", "change_detector", "data", "pro", "Only what's new or changed.", "Compares incoming items with your dataset and passes on new and changed records with field diffs.", ["Field diffs", "New vs changed", "Alerts"], [], ["dataset"], ["Price watch", "Fee updates"]),
  C("comparison_assistant", "Comparison Assistant", "comparison_assistant", "assist", "pro", "A real-time Q&A for your visitors.", "Answers questions over a dataset and builds side-by-side comparison tables with winners highlighted.", ["Natural-language Q&A", "Comparison tables", "Embeddable widget"], [], ["dataset"], ["Compare colleges", "Find hackathons"]),
  C("auto_publisher", "Auto Publisher", "auto_publisher", "publishing", "free", "Publish everywhere after approval.", "Pushes approved content to your site, WordPress, LinkedIn, Telegram, X and webhooks.", ["Multi-channel", "Approval aware", "Delivery receipts"], ["nextjs", "wordpress", "linkedin", "telegram"], ["connections"], ["News → rewrite → publish"]),
  C("notifier", "Notifier", "notifier", "operations", "free", "Digests to Slack, Telegram or email.", "Sends a digest or per-item alerts to Slack, Discord, Telegram, email or a webhook.", ["Digests", "Per-item alerts", "Templates"], ["slack", "telegram", "email_smtp"], ["connections"], ["Daily digest", "Failure alerts"]),
  C("crm_sync", "CRM Sync", "http_action", "sales", "enterprise", "Push leads and records into your CRM.", "Calls your CRM or internal API with templated JSON for each item — HubSpot, Zoho or Google Sheets via Apps Script.", ["Templated JSON", "Allowlisted hosts", "Retries"], ["rest_api"], ["connections"], ["Lead capture"]),
  C("report_builder", "Report Builder", "report_builder", "operations", "pro", "Turns runs into readable reports.", "Summarises items or a run's output into a markdown report saved as content.", ["Executive summary", "Highlights", "Markdown"], [], [], ["Weekly site health report"]),
  C("support_assistant", "Support Assistant", "custom_llm", "support", "pro", "Draft answers for support tickets.", "Reads incoming tickets and drafts answers from your help docs for a human to approve.", ["Drafts replies", "Uses your docs", "Human approval"], ["rest_api"], [], ["Ticket triage"], { availability: "beta" }),
];

const KIND_ICON: Partial<Record<AgentKind, string>> = {};
for (const t of AGENT_TYPES) KIND_ICON[t.kind] = t.icon;

const TOOLS: ToolInfo[] = (
  [
    ["web.fetch", "Fetch web page", "Downloads a public URL with robots.txt and rate limits respected.", "web", ["network:public"], false],
    ["web.search", "Web search", "Searches the web and returns ranked results.", "web", ["network:public"], false],
    ["rss.read", "Read RSS", "Reads RSS/Atom feeds.", "web", ["network:public"], false],
    ["sitemap.read", "Read sitemap", "Lists URLs from sitemap.xml files.", "web", ["network:public"], false],
    ["html.extract", "HTML extract", "Extracts fields with CSS selectors.", "data", [], false],
    ["ai.extract", "AI extract", "Extracts typed fields from page text with the model.", "ai", ["model:call"], false],
    ["seo.analyze", "SEO analyse", "Checks titles, meta, headings, canonicals and structured data.", "seo", [], false],
    ["dataset.read", "Read dataset", "Reads records from a workspace dataset.", "data", ["dataset:read"], false],
    ["dataset.upsert", "Upsert records", "Creates or updates dataset records by key.", "data", ["dataset:write"], false],
    ["content.save", "Save content", "Saves content items and variants.", "data", ["content:write"], false],
    ["publish.connection", "Publish to connection", "Publishes content to a connected site or channel.", "publish", ["external:side_effect"], true],
    ["http.request", "HTTP request", "Calls an allowlisted REST connection.", "integration", ["external:side_effect"], true],
    ["notify.send", "Send notification", "Sends a message to Slack, Discord, Telegram or email.", "notify", ["external:side_effect"], true],
    ["image.discover", "Discover image", "Finds og:image and in-page images with credits.", "web", ["network:public"], false],
    ["model.generate", "Model generate", "Generates text with the workspace model.", "ai", ["model:call"], false],
  ] as const
).map(([key, name, description, category, permissions, side]) => ({
  key,
  name,
  description,
  version: "1.0.0",
  category,
  input_schema: { type: "object" },
  output_schema: { type: "object" },
  permissions: [...permissions],
  requires_connection: key === "publish.connection" ? (["nextjs", "wordpress", "linkedin", "telegram", "x", "webhook"] as ConnectionKind[]) : key === "notify.send" ? (["slack", "discord", "telegram", "email_smtp"] as ConnectionKind[]) : key === "http.request" ? (["rest_api"] as ConnectionKind[]) : null,
  timeout_s: side ? 30 : 20,
  retries: side ? 3 : 2,
  side_effects: side,
}));

const TOOLS_BY_KIND: Record<AgentKind, string[]> = {
  web_scraper: ["web.fetch", "rss.read", "sitemap.read", "html.extract", "ai.extract"],
  news_monitor: ["rss.read", "web.search", "web.fetch"],
  persona_rewriter: ["model.generate"],
  multi_format: ["model.generate", "content.save"],
  seo_optimizer: ["seo.analyze", "model.generate"],
  quality_gate: ["model.generate"],
  data_transform: ["model.generate"],
  auto_publisher: ["publish.connection"],
  dataset_builder: ["web.fetch", "ai.extract", "dataset.upsert"],
  comparison_assistant: ["dataset.read", "model.generate"],
  custom_llm: ["model.generate"],
  researcher: ["web.search", "web.fetch", "model.generate"],
  fact_checker: ["web.fetch", "model.generate"],
  site_auditor: ["sitemap.read", "web.fetch", "seo.analyze"],
  image_finder: ["image.discover", "web.fetch"],
  change_detector: ["dataset.read"],
  http_action: ["http.request"],
  notifier: ["notify.send"],
  report_builder: ["model.generate", "content.save"],
};

const PERMS: Record<Role, Permission[]> = {
  owner: ["workspace.manage", "members.manage", "agents.manage", "agents.run", "content.approve", "integrations.manage", "data.edit", "view"],
  admin: ["workspace.manage", "members.manage", "agents.manage", "agents.run", "content.approve", "integrations.manage", "data.edit", "view"],
  developer: ["agents.manage", "agents.run", "integrations.manage", "data.edit", "view"],
  operator: ["agents.run", "content.approve", "data.edit", "view"],
  analyst: ["view"],
  viewer: ["view"],
};

const SEED_PLAN: Record<string, PlanKey> = { marketpulse: "pro", collegecompass: "business", hackfinder: "starter", ten: "enterprise" };

/* ------------------------------------------------------------------ */
/* Ops store (per workspace)                                            */
/* ------------------------------------------------------------------ */

interface AgentMeta {
  status: ManagedAgent["status"];
  source: ManagedAgent["source"];
  catalog_key: string | null;
  package_key: string | null;
  every_minutes: number | null;
  requires_approval: boolean;
  limits: ManagedAgent["limits"];
  versions: AgentVersion[];
  soloPipelineId: string | null;
}

interface OpsStore {
  agents: Map<string, AgentMeta>;
  stepOpts: Map<string, StepOptions>; // step id -> options
  approvals: Map<string, { id: string; index: number; label: string | null }[]>; // pipeline id -> approval steps
  pipelineVersions: Map<string, { version: number; steps: unknown[]; trigger: unknown; created_by: string | null; created_at: string }[]>;
  members: Member[];
  audit: AuditEvent[];
  readNotifs: Set<string>;
  allRead: number;
  events: ExecutionEvent[];
  eventKeys: Set<string>;
  installed: Map<string, { version: string; at: string }>;
  deliveries: Map<string, WebhookDelivery[]>;
  plan: PlanKey;
  status: "active" | "suspended";
  onboarding: boolean;
  website: string | null;
}

const stores = new Map<string, OpsStore>();
let eventSeq = 1;
const ME_EMAIL = "rohit@layerflow.dev";

function ops(slug: string): OpsStore {
  let s = stores.get(slug);
  if (!s) {
    const ws = demoWorkspace(slug);
    const rng = seeded(`members-${slug}`);
    const domain = ws?.domain ?? "example.com";
    const people: [string, string, Role][] = [
      ["Rohit Mehra", ME_EMAIL, "owner"],
      ["Ananya Iyer", `ananya@${domain}`, "admin"],
      ["Karan Shah", `karan@${domain}`, "developer"],
      ["Meera Pillai", `meera@${domain}`, "operator"],
      ["Arjun Rao", `arjun@${domain}`, "viewer"],
    ];
    const isNew = !SEED_PLAN[slug];
    s = {
      agents: new Map(),
      stepOpts: new Map(),
      approvals: new Map(),
      pipelineVersions: new Map(),
      members: (isNew ? people.slice(0, 1) : people).map(([name, email, role], i) => ({
        id: `mem_${slug}_${i}`,
        user_id: i === 0 ? DEMO_OWNER_ID : `usr_${slug}_${i}`,
        email,
        name,
        role,
        status: i === 4 ? "invited" : "active",
        last_login_at: i === 4 ? null : hoursAgo(Math.round(rng() * 60) + i),
        created_at: daysAgo(40 - i * 5),
      })),
      audit: [],
      readNotifs: new Set(),
      allRead: 0,
      events: [],
      eventKeys: new Set(),
      installed: new Map(),
      deliveries: new Map(),
      plan: SEED_PLAN[slug] ?? "free",
      status: "active",
      onboarding: false,
      website: ws?.domain ? `https://${ws.domain}` : null,
    };
    if (ws?.blueprint && !isNew) s.installed.set(ws.blueprint, { version: "1.2.0", at: ws.created_at });
    if (!isNew) {
      const seedAudit: [number, string, string, string][] = [
        [30, ME_EMAIL, "workspace.created", "workspace"],
        [29, ME_EMAIL, "package.installed", "package"],
        [12, `ananya@${domain}`, "member.invited", "member"],
        [6, `karan@${domain}`, "agent.updated", "agent"],
        [3, ME_EMAIL, "api_key.created", "api_key"],
        [1, "system", "connection.tested", "connection"],
      ];
      s.audit = seedAudit.map(([d, actor, action, entity]) => ({ id: uid("aud_"), at: daysAgo(d), actor, action, entity, entity_id: null, detail: {} }));
    }
    stores.set(slug, s);
  }
  return s;
}

function audit(slug: string, action: string, entity: string, entity_id: string | null, detail: Record<string, unknown> = {}) {
  ops(slug).audit.unshift({ id: uid("aud_"), at: new Date().toISOString(), actor: ME_EMAIL, action, entity, entity_id, detail });
}

/* Calls into the platform mock with a derived request. */
function P<T>(req: DemoRequest, method: DemoMethod, path: string, body?: unknown, query: Record<string, string> = {}): T {
  const out = handlePlatform({ ...req, method, path, segments: path.split("/").filter(Boolean), query, body });
  if (out === UNHANDLED) throw new DemoError(404, "not_found", `No route ${path}`);
  return out as T;
}

const SOLO = "__agent__:";

function meta(req: DemoRequest, a: Agent): AgentMeta {
  const s = ops(req.workspace);
  let m = s.agents.get(a.id);
  if (!m) {
    const ws = demoWorkspace(req.workspace);
    const seededAgent = Date.now() - new Date(a.created_at).getTime() > 60 * 60_000;
    const every = a.kind === "news_monitor" || a.kind === "web_scraper" ? 60 : a.kind === "dataset_builder" ? 1440 : null;
    m = {
      status: a.enabled ? "active" : "disabled",
      source: seededAgent && ws?.blueprint ? "package" : "custom",
      catalog_key: null,
      package_key: seededAgent ? (ws?.blueprint ?? null) : null,
      every_minutes: seededAgent ? every : null,
      requires_approval: a.kind === "auto_publisher",
      limits: { max_items: 50, timeout_s: 300, max_retries: 2 },
      versions: [],
      soloPipelineId: null,
    };
    m.versions.push({ version: 1, config: JSON.parse(JSON.stringify(a.config)), model: a.model, note: "Initial version", created_by: ME_EMAIL, created_at: a.created_at });
    if (seededAgent) {
      m.versions.push({ version: 2, config: JSON.parse(JSON.stringify(a.config)), model: a.model, note: "Tuned limits", created_by: ME_EMAIL, created_at: a.updated_at });
    }
    s.agents.set(a.id, m);
  }
  return m;
}

function runsFor(req: DemoRequest): PipelineRun[] {
  return P<{ items: PipelineRun[] }>(req, "GET", "/runs", undefined, { limit: "500" }).items;
}

function managed(req: DemoRequest, a: Agent, runs?: PipelineRun[]): ManagedAgent {
  const m = meta(req, a);
  const all = runs ?? runsFor(req);
  let live: AgentLifecycle["live"] = null;
  let lastError: string | null = null;
  for (const r of all) {
    for (const st of r.steps) {
      if (st.agent_id !== a.id) continue;
      if (st.status === "running" && !live) live = { run_id: r.id, started_at: st.started_at ?? r.created_at, message: st.logs[st.logs.length - 1]?.message ?? "Starting…" };
      if (st.status === "failed" && !lastError) lastError = st.error;
    }
  }
  const lc: AgentLifecycle = {
    status: m.status,
    version: m.versions.length,
    source: m.source,
    catalog_key: m.catalog_key,
    package_key: m.package_key,
    schedule: { every_minutes: m.every_minutes, next_run_at: m.every_minutes && m.status === "active" ? minutesFromNow(Math.max(3, Math.round(m.every_minutes * 0.37))) : null },
    requires_approval: m.requires_approval,
    limits: m.limits,
    tools: TOOLS_BY_KIND[a.kind] ?? ["model.generate"],
    live,
    last_error: lastError,
  };
  return { ...a, ...lc };
}

/* ------------------------------------------------------------------ */
/* Execution events, derived from the (time-driven) mock runs           */
/* ------------------------------------------------------------------ */

const KIND_LOGS: Partial<Record<AgentKind, (n: number) => string[]>> = {
  researcher: (n) => [`Searched the web · ${n + 9} results`, `Read ${Math.min(8, n + 4)} sources`, `Built evidence pack with ${n + 6} cited facts`],
  fact_checker: (n) => [`Extracted ${n * 3 + 4} claims`, `Verified ${n * 3 + 2} claims against sources`, `2 claims unsupported → flagged`],
  site_auditor: () => ["Crawled 25 pages", "8 missing meta descriptions", "3 duplicate title tags · 2 pages without H1", "Report saved"],
  image_finder: (n) => [`Checked ${n} source pages for images`, `Found ${Math.max(1, n - 1)} lead images ≥ 1000px with credits`],
  change_detector: (n) => [`Compared ${n} items with dataset`, `${Math.max(1, Math.round(n / 4))} new · ${Math.max(1, Math.round(n / 5))} changed · rest unchanged`],
  http_action: (n) => [`POST /leads × ${n}`, `${n} × 201 Created · avg 240 ms`],
  notifier: (n) => [`Built digest of ${n} items`, "Delivered to #alerts (200 OK)"],
  report_builder: (n) => [`Summarised ${n} items`, "Report saved as content (1,240 words)"],
};

const TOOL_FOR_LOG: [RegExp, string][] = [
  [/rss|feed/i, "rss.read"],
  [/fetch|crawl|page/i, "web.fetch"],
  [/search/i, "web.search"],
  [/extract/i, "ai.extract"],
  [/upsert|record|dataset/i, "dataset.upsert"],
  [/publish|post(ed)? to|deliver|telegram|linkedin|wordpress|next\.js/i, "publish.connection"],
];

function deriveEvents(slug: string, runs: PipelineRun[]) {
  const s = ops(slug);
  const fresh: ExecutionEvent[] = [];
  const push = (key: string, at: string | null, ev: Omit<ExecutionEvent, "id" | "at">) => {
    if (!at || s.eventKeys.has(key)) return;
    s.eventKeys.add(key);
    fresh.push({ id: 0, at, ...ev });
  };
  for (const r of [...runs].reverse()) {
    const base = { run_id: r.id, step_id: null, agent_id: null, agent_name: null, level: "info" as const, data: {} };
    push(`${r.id}:queued`, r.created_at, { ...base, type: "run.queued", message: `Run queued · ${r.pipeline_name}`, data: { trigger: r.trigger } });
    if (r.started_at) push(`${r.id}:started`, r.started_at, { ...base, type: "run.started", message: `Run started · ${r.steps.length} step${r.steps.length === 1 ? "" : "s"}` });
    r.steps.forEach((st, i) => {
      const sb = { run_id: r.id, step_id: st.step_id, agent_id: st.agent_id, agent_name: st.agent_name, data: {} as Record<string, unknown> };
      if (st.status === "skipped") {
        push(`${r.id}:${i}:skipped`, st.finished_at ?? r.finished_at ?? r.created_at, { ...sb, level: "warn", type: "step.skipped", message: `${st.agent_name} skipped`, data: { reason: st.error ?? "condition not met" } });
        return;
      }
      if (!st.started_at) return;
      push(`${r.id}:${i}:start`, st.started_at, { ...sb, level: "info", type: "step.started", message: `${st.agent_name} started`, data: { items_in: st.items_in } });
      const custom = KIND_LOGS[st.kind as AgentKind];
      const lines = custom ? custom(Math.max(st.items_in, st.items_out, 3)) : st.logs.map((l) => l.message);
      const t0 = new Date(st.started_at).getTime();
      const t1 = st.finished_at ? new Date(st.finished_at).getTime() : Date.now();
      const visible = st.finished_at ? lines.length : Math.max(1, Math.min(lines.length, st.logs.length || 1));
      lines.slice(0, visible).forEach((msg, j) => {
        const at = custom ? new Date(t0 + ((j + 1) / (lines.length + 1)) * Math.max(500, t1 - t0)).toISOString() : (st.logs[j]?.at ?? st.started_at);
        const tool = TOOL_FOR_LOG.find(([re]) => re.test(msg))?.[1];
        const lvl = custom ? "info" : (st.logs[j]?.level ?? "info");
        if (tool) push(`${r.id}:${i}:tool:${j}`, at, { ...sb, level: lvl, type: "tool.called", message: msg, data: { tool, duration_ms: 180 + ((j * 137) % 900) } });
        else if (/model|rewrote|wrote|generated|summar/i.test(msg)) push(`${r.id}:${i}:model:${j}`, at, { ...sb, level: lvl, type: "model.called", message: msg, data: { model: "qwen2.5:7b-instruct" } });
        else push(`${r.id}:${i}:log:${j}`, at, { ...sb, level: lvl, type: "step.log", message: msg, data: {} });
      });
      if (st.status === "succeeded" && st.finished_at)
        push(`${r.id}:${i}:done`, st.finished_at, { ...sb, level: "info", type: "step.finished", message: `${st.agent_name} finished · ${st.items_in} → ${st.items_out} items`, data: { items_in: st.items_in, items_out: st.items_out, duration_ms: st.duration_ms } });
      if (st.status === "failed")
        push(`${r.id}:${i}:fail`, st.finished_at ?? r.finished_at ?? new Date().toISOString(), { ...sb, level: "error", type: "step.failed", message: `${st.agent_name} failed`, data: { error: st.error } });
    });
    const endAt = r.finished_at;
    const end: Partial<Record<string, [ExecutionEventType, ExecutionEvent["level"], string]>> = {
      succeeded: ["run.finished", "info", `Run finished · ${r.items_out} items · ${r.content_created} content`],
      failed: ["run.failed", "error", `Run failed${r.error ? ` · ${r.error}` : ""}`],
      cancelled: ["run.cancelled", "warn", "Run cancelled"],
    };
    const e = end[r.status];
    if (e && endAt) push(`${r.id}:end`, endAt, { ...base, type: e[0], level: e[1], message: e[2] });
    if (r.status === "awaiting_approval") {
      const last = r.steps.filter((x) => x.finished_at).map((x) => x.finished_at as string).sort().pop() ?? r.created_at;
      push(`${r.id}:approval`, last, { ...base, type: "run.awaiting_approval", level: "warn", message: "Waiting for approval before publishing" });
    }
  }
  fresh.sort((a, b) => a.at.localeCompare(b.at));
  for (const ev of fresh) {
    ev.id = eventSeq++;
    s.events.push(ev);
  }
  if (s.events.length > 3000) s.events = s.events.slice(-3000);
}

function eventsFor(req: DemoRequest, filter: (e: ExecutionEvent) => boolean): { items: ExecutionEvent[] } {
  const runs = runsFor(req);
  deriveEvents(req.workspace, runs);
  const after = Number(req.query.after ?? 0) || 0;
  const limit = Math.min(500, Number(req.query.limit ?? 100) || 100);
  const items = ops(req.workspace).events.filter((e) => e.id > after && filter(e));
  return { items: after ? items.slice(0, limit) : items.slice(-limit) };
}

/* ------------------------------------------------------------------ */
/* Helpers                                                              */
/* ------------------------------------------------------------------ */

function catalogFor(req: DemoRequest, agents: Agent[]): CatalogAgent[] {
  const s = ops(req.workspace);
  const plan = planOf(s.plan);
  return CATALOG.map(({ preset: _preset, ...c }) => {
    void _preset;
    const type = AGENT_TYPES.find((t) => t.kind === c.kind);
    const entitled = c.pricing.tier === "free" || (c.pricing.tier === "pro" && plan.limits.premium_agents) || (c.pricing.tier === "enterprise" && s.plan === "enterprise");
    return {
      ...c,
      kind_category: type?.category ?? "create",
      icon: KIND_ICON[c.kind] ?? "Sparkles",
      tools: TOOLS_BY_KIND[c.kind] ?? [],
      entitled,
      activated_agent_ids: agents.filter((a) => s.agents.get(a.id)?.catalog_key === c.key).map((a) => a.id),
    };
  });
}

function stepView(s: OpsStore, p: Pipeline): Pipeline {
  const steps = p.steps.map((st) => ({ ...st, type: "agent", ...(s.stepOpts.get(st.id) ?? {}) })) as Pipeline["steps"];
  for (const ap of s.approvals.get(p.id) ?? []) {
    steps.splice(Math.min(ap.index, steps.length), 0, { id: ap.id, agent_id: "", agent_name: ap.label ?? "Human approval", type: "approval", label: ap.label } as unknown as Pipeline["steps"][number]);
  }
  return { ...p, steps };
}

type StepIn = { id?: string; agent_id?: string; overrides?: Record<string, unknown> } & StepOptions;

function splitSteps(slug: string, pipelineId: string | null, raw: StepIn[]): { agentSteps: StepIn[]; approvals: { id: string; index: number; label: string | null }[] } {
  const s = ops(slug);
  const agentSteps: StepIn[] = [];
  const approvals: { id: string; index: number; label: string | null }[] = [];
  raw.forEach((st) => {
    if (st.type === "approval") approvals.push({ id: st.id || uid("apv_"), index: agentSteps.length + approvals.length, label: st.label ?? null });
    else {
      const id = st.id || uid("stp_");
      s.stepOpts.set(id, { type: "agent", condition: st.condition ?? null, on_error: st.on_error ?? "stop", retries: st.retries, label: st.label ?? null });
      agentSteps.push({ id, agent_id: st.agent_id, overrides: st.overrides });
    }
  });
  void pipelineId;
  return { agentSteps, approvals };
}

function recordPipelineVersion(slug: string, p: Pipeline) {
  const s = ops(slug);
  const list = s.pipelineVersions.get(p.id) ?? [];
  list.push({ version: list.length + 1, steps: JSON.parse(JSON.stringify(stepView(s, p).steps)), trigger: p.trigger, created_by: ME_EMAIL, created_at: new Date().toISOString() });
  s.pipelineVersions.set(p.id, list);
}

function decorateRun(s: OpsStore, r: PipelineRun, pipelines: Pipeline[]): PipelineRun {
  const p = pipelines.find((x) => x.id === r.pipeline_id);
  let out: PipelineRun = { ...r, agent_id: null, steps: r.steps.map((x) => ({ ...x, type: "agent" as const, label: x.label ?? null, attempts: x.attempts ?? (x.status === "failed" ? 3 : x.status === "pending" ? 0 : 1) })) };
  if (r.pipeline_name.startsWith(SOLO)) out = { ...out, pipeline_name: `${r.pipeline_name.slice(SOLO.length)} · single run`, pipeline_id: null, agent_id: r.steps[0]?.agent_id ?? null };
  const approvals = p ? (s.approvals.get(p.id) ?? []) : [];
  if (!approvals.length) return out;
  const steps: (RunStep & { type?: string; label?: string | null })[] = out.steps.map((st) => ({ ...st, type: "agent" }));
  for (const ap of approvals) {
    const idx = Math.min(ap.index, steps.length);
    const before = steps.slice(0, idx);
    const prevDone = before.every((x) => x.status === "succeeded" || x.status === "skipped");
    const after = steps.slice(idx);
    const afterStarted = after.some((x) => x.status !== "pending");
    const status: RunStep["status"] =
      out.status === "awaiting_approval" && prevDone && !afterStarted ? "running" : afterStarted || out.status === "succeeded" ? "succeeded" : out.status === "failed" || out.status === "cancelled" ? "skipped" : "pending";
    const at = before[before.length - 1]?.finished_at ?? null;
    steps.splice(idx, 0, {
      step_id: ap.id,
      agent_id: "",
      agent_name: ap.label ?? "Human approval",
      kind: "approval",
      type: "approval",
      attempts: 0,
      label: ap.label,
      status,
      started_at: status === "pending" ? null : at,
      finished_at: status === "succeeded" ? (after.find((x) => x.started_at)?.started_at ?? out.finished_at) : null,
      duration_ms: null,
      items_in: 0,
      items_out: 0,
      logs: status === "running" ? [{ at: at ?? out.created_at, level: "warn", message: "Waiting for a reviewer to approve" }] : status === "succeeded" ? [{ at: at ?? out.created_at, level: "info", message: `Approved by ${ME_EMAIL}` }] : [],
      error: null,
    });
  }
  return { ...out, steps };
}

function notifications(req: DemoRequest): { items: NotificationItem[]; unread: number } {
  const s = ops(req.workspace);
  const runs = runsFor(req);
  const items: NotificationItem[] = [];
  for (const r of runs.slice(0, 40)) {
    if (r.status === "awaiting_approval")
      items.push({ id: `n_apv_${r.id}`, at: r.steps.map((x) => x.finished_at ?? "").sort().pop() || r.created_at, kind: "approval_needed", title: "Approval needed", body: `${r.pipeline_name.replace(SOLO, "")} is waiting for you to approve ${r.content_created || "new"} draft${r.content_created === 1 ? "" : "s"}.`, link: `/runs/${r.id}`, read: false });
    if (r.status === "failed") items.push({ id: `n_fail_${r.id}`, at: r.finished_at ?? r.created_at, kind: "run_failed", title: "Run failed", body: `${r.pipeline_name.replace(SOLO, "")}: ${r.error ?? "a step failed"}`, link: `/runs/${r.id}`, read: false });
  }
  const conns = P<{ items: Connection[] }>(req, "GET", "/connections").items;
  for (const c of conns) if (c.status === "error") items.push({ id: `n_conn_${c.id}`, at: c.last_used_at ?? c.created_at, kind: "connection_error", title: `${c.name} needs attention`, body: c.last_error ?? "The last delivery failed.", link: "/connections", read: false });
  items.push({ id: "n_welcome", at: daysAgo(6), kind: "info", title: "New in LayerFlow: approval steps", body: "Add an Approval step anywhere in a workflow to pause it for a human.", link: "/pipelines", read: false });
  for (const n of items) n.read = s.readNotifs.has(n.id) || new Date(n.at).getTime() <= s.allRead;
  items.sort((a, b) => b.at.localeCompare(a.at));
  return { items: items.slice(0, 30), unread: items.filter((n) => !n.read).length };
}

function usage(req: DemoRequest): WorkspaceUsage {
  const s = ops(req.workspace);
  const ws = P<Workspace>(req, "GET", `/workspaces/${req.workspace}`);
  const runs = runsFor(req);
  const rng = seeded(`usage-${req.workspace}`);
  const scale = { free: 1, starter: 4, pro: 14, business: 30, enterprise: 22 }[s.plan];
  const by_day = Array.from({ length: 30 }, (_, i) => {
    const d = new Date(Date.now() - (29 - i) * 86_400_000);
    const r = Math.round(scale * (0.6 + rng()));
    return { day: d.toISOString().slice(0, 10), runs: r, model_tokens: r * Math.round(9000 + rng() * 6000), api_calls: Math.round(r * (20 + rng() * 40)) };
  });
  const today = new Date().toISOString().slice(0, 10);
  const runsToday = runs.filter((r) => r.created_at.slice(0, 10) === today).length;
  by_day[29].runs = Math.max(by_day[29].runs, runsToday);
  const sum = (k: "runs" | "model_tokens" | "api_calls") => by_day.reduce((a, d) => a + d[k], 0);
  return {
    plan: planOf(s.plan),
    period_start: new Date(new Date().getFullYear(), new Date().getMonth(), 1).toISOString(),
    usage: {
      agents: ws.stats.agents,
      members: s.members.length,
      records: ws.stats.records,
      runs_today: by_day[29].runs,
      runs_month: sum("runs"),
      running_now: runs.filter((r) => r.status === "running" || r.status === "queued").length,
      api_calls_today: by_day[29].api_calls,
      model_calls_month: sum("runs") * 7,
      model_tokens_month: sum("model_tokens"),
      items_processed_month: sum("runs") * 23,
    },
    by_day,
    billing_note: "Payments are not connected yet. Plan changes are made by a LayerFlow platform admin; nothing is charged automatically.",
  };
}

function deliveries(req: DemoRequest, conn: Connection): WebhookDelivery[] {
  const s = ops(req.workspace);
  let list = s.deliveries.get(conn.id);
  if (!list) {
    const rng = seeded(`del-${conn.id}`);
    const url = String(conn.config.webhook_url ?? conn.config.site_url ?? conn.config.url ?? conn.config.base_url ?? `https://${conn.kind}.example.com`);
    list = Array.from({ length: 6 }, (_, i) => {
      const ok = !(i === 2 && conn.kind !== "x");
      return {
        id: uid("dlv_"),
        connection_id: conn.id,
        event: i === 4 ? "test" : "content.published",
        url,
        status_code: ok ? 200 : 502,
        ok,
        attempts: ok ? 1 : 3,
        duration_ms: Math.round(120 + rng() * 500),
        error: ok ? null : "Bad gateway from receiver (retried 3×)",
        at: hoursAgo(i * 7 + Math.round(rng() * 5) + 1),
      };
    });
    s.deliveries.set(conn.id, list);
  }
  return list;
}

function report(kind: AgentKind, a: Agent): string | null {
  if (kind === "site_auditor")
    return `## Site audit · ${String(a.config.site_url || "your site")}\n\nCrawled **25 pages** in 14 s.\n\n### Issues\n- **8 pages** missing a meta description\n- **3 duplicate title tags** (\`/news\`, \`/news?page=2\`, \`/archive\`)\n- **2 pages** without an H1\n- **1 broken link** → \`/old-ipo-calendar\` (404)\n\n### Next steps\n1. Add meta descriptions to the 8 listed pages (the SEO Optimizer can draft them).\n2. Canonicalise paginated archive pages.\n3. Fix or redirect the broken link.`;
  if (kind === "report_builder" || kind === "researcher")
    return `## ${kind === "researcher" ? "Evidence pack" : String(a.config.title ?? "Weekly report")}\n\n### Summary\nActivity was steady this week: 12 runs, 58 items processed and 9 pieces of content published.\n\n### Highlights\n- Approval turnaround dropped to **14 minutes** on average.\n- The quality gate dropped **4 duplicates** before publishing.\n\n### Risks\n- One connection failed twice (Telegram chat not found).\n\n### Sources\n1. Run history · LayerFlow\n2. Connection delivery logs`;
  return null;
}

/* ------------------------------------------------------------------ */
/* Me                                                                   */
/* ------------------------------------------------------------------ */

export function meFor(slug: string): Me {
  const ws = demoWorkspace(slug) ?? demoWorkspace(DEMO_DEFAULT_WORKSPACE);
  const s = ops(ws?.slug ?? slug);
  const role: Role = s.members.find((m) => m.user_id === DEMO_OWNER_ID)?.role ?? "owner";
  return {
    user: { id: DEMO_OWNER_ID, email: ME_EMAIL, name: "Rohit Mehra", role: "owner", is_platform_admin: true },
    tenant: {
      id: ws?.id ?? "ws_demo",
      slug: ws?.slug ?? slug,
      name: ws?.name ?? "Demo",
      domain: ws?.domain ?? null,
      timezone: ws?.timezone ?? "Asia/Kolkata",
      site_url: ws?.domain ? `https://${ws.domain}` : null,
      modules: ws?.modules ?? ["pipelines"],
      industry: ws?.industry ?? "other",
      brand_color: ws?.brand_color ?? "#0f766e",
    },
    workspaces: demoWorkspaceLites(),
    csrf_token: "demo",
    provider: "ollama",
    role,
    permissions: PERMS[role],
    support_access: false,
    signup_enabled: true,
  };
}

export function demoOnboarding(slug: string): boolean {
  return ops(slug).onboarding;
}

/* ------------------------------------------------------------------ */
/* Router                                                               */
/* ------------------------------------------------------------------ */

export const handleOps: DemoHandler = (req) => {
  const [root, id, action, sub] = req.segments;
  const body = req.body ?? {};
  const s = ops(req.workspace);
  const M = req.method;

  switch (root) {
    case "auth":
      if (id === "register" && M === "POST") {
        if (!body.company || !body.email || !body.password) throw new DemoError(422, "validation_error", "Company, email and password are required");
        const ws = P<Workspace>(req, "POST", "/workspaces", { name: body.company, industry: body.industry || "other", domain: body.website || null, brand_color: "#0f766e" });
        const st = ops(ws.slug);
        st.onboarding = true;
        st.members[0] = { ...st.members[0], name: body.name || "You", email: body.email };
        try {
          window.localStorage.setItem("lf-workspace", ws.slug);
        } catch {
          /* ignore */
        }
        return meFor(ws.slug);
      }
      return UNHANDLED;

    case "catalog": {
      const agents = P<{ items: Agent[] }>(req, "GET", "/agents").items;
      if (!id && M === "GET") return { items: catalogFor(req, agents) };
      if (id && action === "activate" && M === "POST") {
        const entry = catalogFor(req, agents).find((c) => c.key === id);
        if (!entry) throw new DemoError(404, "not_found", "Catalogue agent not found");
        if (!entry.entitled) throw new DemoError(403, "upgrade_required", `${entry.name} needs the ${entry.pricing.tier === "pro" ? "Pro" : "Enterprise"} plan`);
        const limit = planOf(s.plan).limits.agents;
        if (limit !== -1 && agents.length >= limit) throw new DemoError(429, "quota_exceeded", `Your plan allows ${limit} agents`);
        const created = P<Agent>(req, "POST", "/agents", { name: body.name || entry.name, kind: entry.kind, description: entry.tagline });
        const m = meta(req, created);
        m.source = "platform";
        m.catalog_key = entry.key;
        m.package_key = null;
        audit(req.workspace, "agent.activated", "agent", created.id, { catalog_key: entry.key });
        return managed(req, created);
      }
      return UNHANDLED;
    }

    case "tools":
      return M === "GET" ? { items: TOOLS } : UNHANDLED;

    case "plans":
      return M === "GET" ? { items: PLANS } : UNHANDLED;

    case "agents": {
      if (id === "overview" && M === "GET") {
        const runs = runsFor(req);
        const agents = P<{ items: Agent[] }>(req, "GET", "/agents").items.map((a) => managed(req, a, runs));
        deriveEvents(req.workspace, runs);
        const weekAgo = Date.now() - 7 * 86_400_000;
        const steps = runs.filter((r) => new Date(r.created_at).getTime() > weekAgo).flatMap((r) => r.steps);
        const finished = steps.filter((x) => x.status === "succeeded" || x.status === "failed");
        const pipelines = P<{ items: Pipeline[] }>(req, "GET", "/pipelines").items.filter((p) => !p.name.startsWith(SOLO));
        const overview: AgentsOverview = {
          totals: {
            activated: agents.filter((a) => a.status !== "disabled").length,
            running: agents.filter((a) => a.live).length,
            idle: agents.filter((a) => !a.live && a.status === "active").length,
            paused: agents.filter((a) => a.status === "paused").length,
            scheduled: agents.filter((a) => a.schedule.every_minutes && a.status === "active").length + pipelines.filter((p) => p.trigger.type === "schedule").length,
            awaiting_approval: runs.filter((r) => r.status === "awaiting_approval").length,
            failed_24h: runs.filter((r) => r.status === "failed" && Date.now() - new Date(r.created_at).getTime() < 86_400_000).length,
            executions_7d: steps.length,
            items_processed_7d: steps.reduce((a, x) => a + x.items_out, 0),
            success_rate_7d: finished.length ? finished.filter((x) => x.status === "succeeded").length / finished.length : null,
          },
          upcoming: [
            ...pipelines.filter((p) => p.next_run_at).map((p) => ({ agent_id: null, pipeline_id: p.id, name: p.name, at: p.next_run_at as string })),
            ...agents.filter((a) => a.schedule.next_run_at).map((a) => ({ agent_id: a.id, pipeline_id: null, name: a.name, at: a.schedule.next_run_at as string })),
          ]
            .sort((a, b) => a.at.localeCompare(b.at))
            .slice(0, 6),
          recent: ops(req.workspace).events.slice(-12).reverse(),
        };
        return overview;
      }
      if (!id) {
        if (M === "GET") {
          const runs = runsFor(req);
          return { items: P<{ items: Agent[] }>(req, "GET", "/agents").items.map((a) => managed(req, a, runs)) };
        }
        if (M === "POST") {
          const created = P<Agent>(req, "POST", "/agents", body);
          const m = meta(req, created);
          m.source = "custom";
          audit(req.workspace, "agent.created", "agent", created.id, { kind: created.kind });
          return managed(req, created);
        }
        return UNHANDLED;
      }
      if (action === "test") return UNHANDLED;
      const agent = P<Agent>(req, "GET", `/agents/${id}`);
      const m = meta(req, agent);
      if (!action) {
        if (M === "GET") return managed(req, agent);
        if (M === "PATCH") {
          const { schedule, requires_approval, limits, ...rest } = body as Record<string, unknown>;
          const updated = Object.keys(rest).length ? P<Agent>(req, "PATCH", `/agents/${id}`, rest) : agent;
          if (schedule && typeof schedule === "object") m.every_minutes = ((schedule as { every_minutes?: number | null }).every_minutes ?? null) || null;
          if (requires_approval !== undefined) m.requires_approval = !!requires_approval;
          if (limits && typeof limits === "object") m.limits = { ...m.limits, ...(limits as object) };
          if (rest.config !== undefined || rest.model !== undefined) {
            m.versions.push({ version: m.versions.length + 1, config: JSON.parse(JSON.stringify(updated.config)), model: updated.model, note: typeof body.version_note === "string" && body.version_note ? body.version_note : null, created_by: ME_EMAIL, created_at: new Date().toISOString() });
          }
          audit(req.workspace, "agent.updated", "agent", id, { version: m.versions.length });
          return managed(req, updated);
        }
        if (M === "DELETE") {
          if (m.soloPipelineId) {
            try {
              P(req, "DELETE", `/pipelines/${m.soloPipelineId}`);
            } catch {
              /* ignore */
            }
            m.soloPipelineId = null;
          }
          P(req, "DELETE", `/agents/${id}`);
          s.agents.delete(id);
          audit(req.workspace, "agent.deleted", "agent", id);
          return undefined;
        }
        return UNHANDLED;
      }
      if (M === "POST" && (action === "pause" || action === "resume" || action === "disable")) {
        m.status = action === "pause" ? "paused" : action === "resume" ? "active" : "disabled";
        P(req, "PATCH", `/agents/${id}`, { enabled: m.status !== "disabled" });
        audit(req.workspace, `agent.${action === "resume" ? "resumed" : action === "pause" ? "paused" : "disabled"}`, "agent", id);
        return managed(req, P<Agent>(req, "GET", `/agents/${id}`));
      }
      if (M === "POST" && action === "run") {
        if (m.status !== "active") throw new DemoError(409, "agent_paused", `${agent.name} is ${m.status}. Resume it to run.`);
        const pipes = P<{ items: Pipeline[] }>(req, "GET", "/pipelines").items;
        if (!m.soloPipelineId || !pipes.some((p) => p.id === m.soloPipelineId)) {
          m.soloPipelineId = P<Pipeline>(req, "POST", "/pipelines", { name: `${SOLO}${agent.name}`, steps: [{ agent_id: id }], trigger: { type: "manual" }, require_approval: false }).id;
        }
        const run = P<PipelineRun>(req, "POST", `/pipelines/${m.soloPipelineId}/run`, { trigger: "manual" });
        audit(req.workspace, "agent.run", "agent", id, { run_id: run.id });
        return run;
      }
      if (M === "GET" && action === "versions" && !sub) return { items: [...m.versions].reverse() };
      if (M === "POST" && action === "versions" && sub && req.segments[4] === "restore") {
        const v = m.versions.find((x) => x.version === Number(sub));
        if (!v) throw new DemoError(404, "not_found", "Version not found");
        const updated = P<Agent>(req, "PATCH", `/agents/${id}`, { config: v.config, model: v.model });
        m.versions.push({ version: m.versions.length + 1, config: JSON.parse(JSON.stringify(v.config)), model: v.model, note: `Restored v${v.version}`, created_by: ME_EMAIL, created_at: new Date().toISOString() });
        audit(req.workspace, "agent.version_restored", "agent", id, { version: v.version });
        return managed(req, updated);
      }
      if (M === "GET" && action === "executions") {
        const runs = runsFor(req);
        const items: AgentExecution[] = [];
        for (const r of runs)
          for (const st of r.steps)
            if (st.agent_id === id)
              items.push({
                run_id: r.id,
                step_id: st.step_id,
                pipeline_id: r.pipeline_name.startsWith(SOLO) ? null : r.pipeline_id,
                pipeline_name: r.pipeline_name.startsWith(SOLO) ? null : r.pipeline_name,
                trigger: r.trigger,
                status: r.status === "awaiting_approval" && st.status === "pending" ? "awaiting_approval" : st.status === "pending" ? "queued" : st.status,
                started_at: st.started_at,
                finished_at: st.finished_at,
                duration_ms: st.duration_ms,
                items_in: st.items_in,
                items_out: st.items_out,
                tools_used: TOOLS_BY_KIND[st.kind as AgentKind]?.slice(0, 3) ?? [],
                attempts: st.status === "failed" ? 3 : 1,
                model_calls: AGENT_TYPES.find((t) => t.kind === st.kind)?.uses_model ? Math.max(1, st.items_out) : 0,
                error: st.error,
              });
        return { items: items.slice(0, Number(req.query.limit ?? 50) || 50) };
      }
      if (M === "GET" && action === "outputs") {
        const test = P<AgentTestResult>(req, "POST", `/agents/${id}/test`, { input: {} });
        const content = P<Paged<ContentItem>>(req, "GET", "/content", undefined, { limit: "100" }).items;
        const pipes = P<{ items: Pipeline[] }>(req, "GET", "/pipelines").items.filter((p) => p.steps.some((x) => x.agent_id === id)).map((p) => p.id);
        const ds = typeof agent.config.dataset === "string" ? agent.config.dataset : null;
        const out: AgentOutputs = {
          items: test.items.slice(0, 20),
          content_ids: content.filter((c) => c.pipeline_id && pipes.includes(c.pipeline_id)).map((c) => c.id).slice(0, 10),
          dataset_changes: ds && (agent.kind === "dataset_builder" || agent.kind === "change_detector") ? { dataset_id: ds, created: 2, updated: 5 } : null,
          report: report(agent.kind, agent),
        };
        return out;
      }
      if (M === "GET" && action === "events") return eventsFor(req, (e) => e.agent_id === id);
      return UNHANDLED;
    }

    case "runs": {
      if (id && action === "events" && M === "GET") return eventsFor(req, (e) => e.run_id === id);
      if (id && (action === "approve" || action === "reject") && M === "POST") {
        const run = P<PipelineRun>(req, "GET", `/runs/${id}`);
        const drafts = P<Paged<ContentItem>>(req, "GET", "/content", undefined, { limit: "200" }).items.filter((c) => c.run_id === id && c.status === "draft");
        for (const c of drafts) P(req, "POST", `/content/${c.id}/${action}`, action === "reject" ? { reason: body.reason ?? "Rejected from the run view" } : {});
        if (!drafts.length && run.status === "awaiting_approval" && action === "reject") P(req, "POST", `/runs/${id}/cancel`);
        audit(req.workspace, `run.${action === "approve" ? "approved" : "rejected"}`, "run", id);
        return P<PipelineRun>(req, "GET", `/runs/${id}`);
      }
      return UNHANDLED;
    }

    case "activity":
      if (M === "GET") return eventsFor(req, () => true);
      return UNHANDLED;

    case "events":
      if (id === "stream") throw new DemoError(501, "demo_unavailable", "Streaming is not available in demo mode; poll /events instead");
      return UNHANDLED;

    case "pipelines": {
      if (id && action === "versions" && M === "GET") {
        const list = s.pipelineVersions.get(id);
        if (!list?.length) {
          const p = stepView(s, P<Pipeline>(req, "GET", `/pipelines/${id}`));
          return { items: [{ version: 1, steps: p.steps, trigger: p.trigger, created_by: ME_EMAIL, created_at: p.created_at }] };
        }
        return { items: [...list].reverse() };
      }
      if ((M === "POST" && !id) || (M === "PATCH" && id && !action)) {
        if (!Array.isArray(body.steps)) {
          if (M === "PATCH") return UNHANDLED;
          return UNHANDLED;
        }
        const { agentSteps, approvals } = splitSteps(req.workspace, id ?? null, body.steps as StepIn[]);
        if (!agentSteps.length) throw new DemoError(422, "validation_error", "Add at least one agent step");
        const requireApproval = approvals.length > 0 || !!body.require_approval;
        const p = M === "POST" ? P<Pipeline>(req, "POST", "/pipelines", { ...body, steps: agentSteps, require_approval: requireApproval }) : P<Pipeline>(req, "PATCH", `/pipelines/${id}`, { ...body, steps: agentSteps, require_approval: requireApproval });
        s.approvals.set(p.id, approvals);
        recordPipelineVersion(req.workspace, p);
        audit(req.workspace, M === "POST" ? "workflow.created" : "workflow.updated", "workflow", p.id);
        return stepView(s, p);
      }
      return UNHANDLED;
    }

    case "packages": {
      const agents = P<{ items: Agent[] }>(req, "GET", "/agents").items;
      const blueprints = P<{ items: Blueprint[] }>(req, "GET", "/blueprints").items;
      const pkgs: WorkflowPackage[] = blueprints.map((b) => {
        const kinds = new Set(b.agents.map((a) => a.kind));
        const integrations: ConnectionKind[] = kinds.has("auto_publisher") ? (b.industry === "education" ? ["wordpress"] : ["nextjs", "linkedin"]) : [];
        const inst = s.installed.get(b.key) ?? (b.agents.every((a) => agents.some((x) => x.name === a.name)) ? { version: "1.2.0", at: daysAgo(20) } : null);
        return {
          ...b,
          version: "1.3.0",
          required_integrations: integrations,
          catalog_agents: CATALOG.filter((c) => kinds.has(c.kind)).map((c) => c.key).slice(0, 6),
          installed: inst ? { version: inst.version, at: inst.at, upgrade_available: inst.version !== "1.3.0" } : null,
        };
      });
      if (!id && M === "GET") return { items: pkgs };
      if (id && action === "install" && M === "POST") {
        const pkg = pkgs.find((p) => p.key === id);
        if (!pkg) throw new DemoError(404, "not_found", "Package not found");
        const existing = pkg.agents.filter((a) => agents.some((x) => x.name === a.name)).map((a) => a.name);
        let created = { agents: 0, pipelines: 0, datasets: 0 };
        if (existing.length < pkg.agents.length) {
          if (existing.length === 0) {
            const r = P<{ agents: Agent[]; pipelines: Pipeline[]; datasets: unknown[] }>(req, "POST", `/blueprints/${id}/apply`);
            created = { agents: r.agents.length, pipelines: r.pipelines.length, datasets: r.datasets.length };
          } else {
            for (const a of pkg.agents.filter((x) => !existing.includes(x.name))) {
              P(req, "POST", "/agents", { name: a.name, kind: a.kind, description: a.description });
              created.agents += 1;
            }
          }
        }
        s.installed.set(pkg.key, { version: "1.3.0", at: new Date().toISOString() });
        audit(req.workspace, "package.installed", "package", pkg.key, { created });
        const res: PackageInstallResult = { created, skipped: existing, package: { key: pkg.key, version: "1.3.0" } };
        return res;
      }
      return UNHANDLED;
    }

    case "members": {
      if (!id && M === "GET") return { items: s.members };
      if (!id && M === "POST") {
        const email = String(body.email ?? "").trim().toLowerCase();
        if (!/^\S+@\S+\.\S+$/.test(email)) throw new DemoError(422, "validation_error", "Enter a valid email address");
        if (s.members.some((m) => m.email === email)) throw new DemoError(409, "already_member", `${email} is already a member`);
        const member: Member = { id: uid("mem_"), user_id: uid("usr_"), email, name: body.name || null, role: (body.role as Role) || "viewer", status: "invited", last_login_at: null, created_at: new Date().toISOString() };
        s.members.push(member);
        audit(req.workspace, "member.invited", "member", member.id, { email, role: member.role });
        const res: InviteResult = { member, temp_password: `lf-${Math.random().toString(36).slice(2, 6)}-${Math.random().toString(36).slice(2, 6)}-${Math.random().toString(36).slice(2, 6)}` };
        return res;
      }
      const m = s.members.find((x) => x.id === id);
      if (!m) throw new DemoError(404, "not_found", "Member not found");
      const owners = s.members.filter((x) => x.role === "owner");
      if (M === "PATCH") {
        if (m.role === "owner" && body.role !== "owner" && owners.length === 1) throw new DemoError(409, "last_owner", "The last owner can't be demoted");
        m.role = body.role ?? m.role;
        audit(req.workspace, "member.role_changed", "member", m.id, { role: m.role });
        return m;
      }
      if (M === "DELETE") {
        if (m.role === "owner" && owners.length === 1) throw new DemoError(409, "last_owner", "The last owner can't be removed");
        s.members = s.members.filter((x) => x.id !== id);
        audit(req.workspace, "member.removed", "member", id, { email: m.email });
        return undefined;
      }
      return UNHANDLED;
    }

    case "usage":
      return M === "GET" ? usage(req) : UNHANDLED;

    case "audit": {
      if (M !== "GET") return UNHANDLED;
      let items = s.audit;
      if (req.query.action) items = items.filter((e) => e.action.includes(req.query.action));
      return { items: items.slice(0, Number(req.query.limit ?? 100) || 100) };
    }

    case "notifications": {
      if (!id && M === "GET") return notifications(req);
      if (id === "read-all" && M === "POST") {
        s.allRead = Date.now();
        return notifications(req);
      }
      return UNHANDLED;
    }

    case "connections": {
      if (id && action === "deliveries" && M === "GET") {
        const conn = P<{ items: Connection[] }>(req, "GET", "/connections").items.find((c) => c.id === id);
        if (!conn) throw new DemoError(404, "not_found", "Connection not found");
        return { items: deliveries(req, conn) };
      }
      return UNHANDLED;
    }

    case "platform": {
      if (id === "health" && M === "GET") {
        const health: PlatformHealth = {
          provider: "ollama",
          model: { status: "ok", detail: "qwen2.5:7b-instruct + qwen2.5:3b-instruct loaded (CPU)", models: ["qwen2.5:7b-instruct", "qwen2.5:3b-instruct", "nomic-embed-text"] },
          queue: { queued: 1, running: 2, failed_24h: 2, dead: 0, oldest_queued_age_s: 4 },
          workers: [
            { id: "worker-1 · mac-studio", last_seen: minutesAgo(0.2), running: 1 },
            { id: "worker-2 · mac-studio", last_seen: minutesAgo(0.4), running: 1 },
          ],
          errors_24h: [
            { at: hoursAgo(3), workspace: "marketpulse", message: "Telegram: chat not found (400)" },
            { at: hoursAgo(9), workspace: "collegecompass", message: "nirfindia.org timed out after 20s (retried 2×)" },
          ],
        };
        return health;
      }
      return UNHANDLED;
    }

    case "workspaces": {
      if (id && M === "PATCH" && (body.plan !== undefined || body.status !== undefined || body.website !== undefined || body.models !== undefined)) {
        const so = ops(id);
        if (body.website !== undefined) so.website = body.website ? String(body.website) : null;
        if (body.plan) so.plan = body.plan as PlanKey;
        if (body.status) so.status = body.status;
        audit(id, "workspace.plan_changed", "workspace", id, { plan: so.plan, status: so.status });
        const { plan: _p, status: _s, website: _w, models: _m, ...rest } = body as Record<string, unknown>;
        void _p;
        void _s;
        void _w;
        void _m;
        if (Object.keys(rest).length) P(req, "PATCH", `/workspaces/${id}`, rest);
        return P<Workspace>(req, "GET", `/workspaces/${id}`);
      }
      return UNHANDLED;
    }

    default:
      return UNHANDLED;
  }
};

/* ------------------------------------------------------------------ */
/* Post-processing of platform responses (decorations)                  */
/* ------------------------------------------------------------------ */

function decorateWorkspace(w: Workspace): Workspace {
  const so = ops(w.slug);
  return { ...w, status: so.status, plan: so.plan, website: so.website } as Workspace;
}

export function opsPostProcess(req: DemoRequest, out: unknown): unknown {
  if (!out || typeof out !== "object") return out;
  const [root, id, action] = req.segments;
  const s = ops(req.workspace);
  const o = out as Record<string, unknown>;
  if (root === "pipelines" && req.method === "GET") {
    if (!id) return { ...o, items: (o.items as Pipeline[]).filter((p) => !p.name.startsWith(SOLO)).map((p) => stepView(s, p)) };
    if (!action) return stepView(s, out as Pipeline);
  }
  if (root === "runs" && req.method !== "DELETE") {
    const pipes = P<{ items: Pipeline[] }>(req, "GET", "/pipelines").items;
    if (Array.isArray(o.items)) {
      let items = o.items as PipelineRun[];
      if (req.query.agent_id) items = items.filter((r) => r.steps.some((x) => x.agent_id === req.query.agent_id));
      return { ...o, items: items.map((r) => decorateRun(s, r, pipes)) };
    }
    if ("steps" in o && "pipeline_id" in o) return decorateRun(s, out as PipelineRun, pipes);
  }
  if (root === "pipelines" && action === "run") return decorateRun(s, out as PipelineRun, P<{ items: Pipeline[] }>(req, "GET", "/pipelines").items);
  if (root === "dashboard" && id === "workspace") {
    const pipes = P<{ items: Pipeline[] }>(req, "GET", "/pipelines").items;
    const d = out as { workspace: Workspace; recent_runs: PipelineRun[] };
    return { ...d, workspace: decorateWorkspace(d.workspace), recent_runs: d.recent_runs.map((r) => decorateRun(s, r, pipes)) };
  }
  if (root === "workspaces" && req.method !== "DELETE") {
    if (Array.isArray(o.items)) return { ...o, items: (o.items as Workspace[]).map(decorateWorkspace) };
    if ("slug" in o) return decorateWorkspace(out as Workspace);
  }
  if (root === "platform" && id === "overview") {
    const ov = out as { workspaces: Workspace[] };
    return { ...ov, workspaces: ov.workspaces.map(decorateWorkspace) };
  }
  return out;
}
