"""Agent catalogue: platform-owned, ready-to-activate agents. Each entry is an agent kind (the engine) with a
preset configuration, the tools it uses, its integrations and a pricing tier. Activating one creates a normal
agent in the workspace (source "platform") that the customer then configures."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.platform.blueprints import HACKATHON_EXTRACT
from app.platform.catalog import AGENT_KINDS
from app.platform.tools import KIND_TOOLS

PUBLISH_TARGETS = ["nextjs", "wordpress", "ghost", "webhook", "linkedin", "telegram", "x"]
MESSAGE_TARGETS = ["telegram", "slack", "discord", "email_smtp", "webhook"]


@dataclass(frozen=True)
class CatalogEntry:
    key: str
    name: str
    tagline: str
    description: str
    category: str
    kind: str
    icon: str
    capabilities: list[str]
    config: dict[str, Any] = field(default_factory=dict)
    model: str | None = None
    integrations: list[str] = field(default_factory=list)
    required_config: list[str] = field(default_factory=list)
    example_workflows: list[str] = field(default_factory=list)
    tier: str = "free"
    price_inr_month: int | None = None
    pricing_note: str | None = None
    availability: str = "available"
    version: str = "1.0.0"
    tools: list[str] | None = None

    @property
    def tool_keys(self) -> list[str]:
        return list(self.tools or KIND_TOOLS.get(self.kind, []))

    def out(self, *, entitled: bool, activated: list[str]) -> dict[str, Any]:
        return {
            "key": self.key, "name": self.name, "tagline": self.tagline, "description": self.description,
            "category": self.category, "kind": self.kind, "kind_category": AGENT_KINDS[self.kind].category,
            "icon": self.icon, "capabilities": self.capabilities, "tools": self.tool_keys, "integrations": self.integrations,
            "required_config": self.required_config, "example_workflows": self.example_workflows,
            "pricing": {"tier": self.tier, "price_inr_month": self.price_inr_month, "note": self.pricing_note},
            "availability": self.availability, "version": self.version, "docs": f"docs/agents/{self.key}.md",
            "entitled": entitled, "activated_agent_ids": activated,
        }


def _e(**kw: Any) -> CatalogEntry:
    return CatalogEntry(**kw)


PRO = {"tier": "pro", "price_inr_month": 999, "pricing_note": "Included in Pro and above"}

CATALOG: dict[str, CatalogEntry] = {
    e.key: e
    for e in (
        _e(key="seo_auditor", name="SEO Site Auditor", tagline="Find every technical and on-page SEO problem",
           description="Crawls your website and checks titles, meta descriptions, H1s, canonicals, Open Graph, JSON-LD, broken "
           "pages and thin content, then writes a prioritised fix list.", category="seo", kind="site_auditor", icon="ScanSearch",
           capabilities=["Sitemap + link crawl", "On-page checks", "Prioritised report"], required_config=["site_url"],
           example_workflows=["Weekly SEO audit → report → Slack"]),
        _e(key="seo_optimizer", name="SEO Optimizer", tagline="Titles, meta, slugs and JSON-LD for every article",
           description="Adds rule-checked SEO metadata to content before it is published.", category="seo", kind="seo_optimizer",
           icon="Search", capabilities=["Title 30–60", "Meta 140–158", "Slug rules", "Article JSON-LD"],
           example_workflows=["Writer → SEO Optimizer → Publisher"]),
        _e(key="research_analyst", name="Research Analyst", tagline="Cited answers from the open web",
           description="Searches the news and your sources, reads them and builds an evidence pack where every fact cites its source.",
           category="research", kind="researcher", icon="BookOpenCheck", model="writer",
           capabilities=["News search", "Source reading", "Cited evidence pack"], example_workflows=["Question → Research → Report → Email"], **PRO),
        _e(key="news_discovery", name="News Discovery", tagline="Fresh stories on your topics, de-duplicated",
           description="Watches Google News and your feeds for keywords and passes on recent, de-duplicated stories.", category="research",
           kind="news_monitor", icon="Radar", capabilities=["Keyword search", "Feed monitoring", "Recency + dedupe"],
           required_config=["keywords"], example_workflows=["News → Writer → Publisher"]),
        _e(key="topic_monitor", name="Topic Monitor", tagline="Track pages and feeds you care about",
           description="Collects new items from the feeds, sitemaps and pages you list.", category="research", kind="web_scraper",
           icon="Rss", config={"mode": "auto", "max_items": 15}, capabilities=["RSS / sitemap / page collection"],
           required_config=["sources"], example_workflows=["Topic Monitor → Digest → Telegram"]),
        _e(key="content_writer", name="Content Writer", tagline="Original blog posts grounded in sources",
           description="Writes blog posts in your voice using only facts from the source material.", category="content",
           kind="persona_rewriter", icon="PenLine", model="writer",
           config={"output_format": "blog_post", "target_words": 800, "tone": "conversational"},
           capabilities=["Brand voice", "No invented numbers", "Markdown"], example_workflows=["News → Writer → SEO → Publisher"]),
        _e(key="editor_persona", name="Editor / Persona", tagline="Rewrite anything in a persona or brand voice",
           description="Rewrites items as news articles in a defined persona.", category="content", kind="persona_rewriter",
           icon="UserPen", model="writer", config={"output_format": "article", "target_words": 450},
           capabilities=["Persona voice", "Grounded rewrite"], example_workflows=["Scraper → Editor → Format Studio"]),
        _e(key="multiformat_studio", name="Multi-format Studio", tagline="One story, every channel",
           description="LinkedIn, X thread, Instagram, newsletter, video script and WhatsApp from one item, within platform limits.",
           category="content", kind="multi_format", icon="LayoutGrid", model="writer",
           capabilities=["9 formats", "Platform limits enforced"], example_workflows=["Writer → Studio → Publisher"], **PRO),
        _e(key="fact_checker", name="Fact Checker", tagline="Every claim checked against its source",
           description="Labels each claim verified, unsupported or contradicted; numbers must appear in the source.",
           category="content", kind="fact_checker", icon="BadgeCheck", capabilities=["Number grounding", "Claim verdicts"],
           example_workflows=["Writer → Fact Checker → Approval → Publisher"], **PRO),
        _e(key="source_verifier", name="Source Verifier", tagline="Quality gate before anything ships",
           description="Checks numbers against sources, banned phrases, length and duplicates, with an optional model rubric.",
           category="content", kind="quality_gate", icon="ShieldCheck", config={"use_model_rubric": True},
           capabilities=["Grounding", "Banned phrases", "Duplicates", "Rubric"], example_workflows=["Writer → Source Verifier → Publisher"]),
        _e(key="web_data_extractor", name="Web Data Extractor", tagline="Structured data from any page",
           description="Extracts the fields you define from pages with CSS selectors or AI.", category="data", kind="web_scraper",
           icon="Table", config={"mode": "ai", "follow_links": True}, capabilities=["CSS or AI extraction", "Typed fields"],
           required_config=["sources", "extract_fields"], example_workflows=["Extractor → Data Cleaner → Dataset Sync"], **PRO),
        _e(key="institution_researcher", name="College / Institution Researcher", tagline="Fees, placements and rankings into a dataset",
           description="Reads institution pages (listing → detail) and upserts fees, placements, rankings and courses into a dataset.",
           category="data", kind="dataset_builder", icon="GraduationCap", config={"mode": "ai", "max_pages": 20},
           capabilities=["Listing + detail crawl", "AI extraction", "Upsert by key"], required_config=["dataset", "sources"],
           example_workflows=["Institution Researcher → Change Detector → Notifier"], **PRO),
        _e(key="image_discovery", name="Image Discovery", tagline="Permitted lead images with credit",
           description="Finds the lead image of each story's own page with dimensions and credit.", category="content",
           kind="image_finder", icon="Image", capabilities=["og:image / JSON-LD", "Size filter", "Credit"],
           example_workflows=["News → Image Discovery → Publisher"]),
        _e(key="change_detector", name="Change Detector", tagline="Know when a price, fee or date changes",
           description="Compares new data with your dataset and passes on only what is new or changed, with diffs.", category="data",
           kind="change_detector", icon="GitCompare", capabilities=["Field diffs", "New / changed / unchanged"],
           required_config=["dataset"], example_workflows=["Price Tracker → Change Detector → Telegram"], **PRO),
        _e(key="data_cleaner", name="Data Cleaner / Sorter", tagline="Dedupe, filter, sort, categorise",
           description="Removes duplicates, filters (e.g. deadline after today), sorts by numbers or dates and categorises.",
           category="data", kind="data_transform", icon="Filter", capabilities=["Dedupe", "Filters", "Date sort", "AI categories"],
           example_workflows=["Scraper → Data Cleaner → Dataset Sync"]),
        _e(key="dataset_sync", name="Dataset Sync", tagline="Save pipeline items into a dataset",
           description="Upserts the items a workflow produced into a dataset your website reads through the public API.",
           category="data", kind="dataset_builder", icon="DatabaseZap", config={"source_mode": "pipeline_items"},
           capabilities=["Upsert by key", "Field mapping"], required_config=["dataset"], example_workflows=["Cleaner → Dataset Sync"]),
        _e(key="lead_qualifier", name="Lead Qualifier", tagline="Score and route every lead",
           description="Scores each lead 0–100 with a reason and a suggested course/product category.", category="sales",
           kind="custom_llm", icon="Target", model="fast",
           config={"prompt": "Score this lead from 0 to 100 for how likely they are to enrol/buy, give a one-line reason and the best-fit "
                             "category.\n\nLead: {{title}}\nDetails: {{data}}\nMessage: {{text}}",
                   "output_fields": [{"key": "score", "label": "Score (0-100)", "type": "number"},
                                     {"key": "reason", "label": "Reason", "type": "text"},
                                     {"key": "category", "label": "Category", "type": "text"}], "temperature": 0.1},
           capabilities=["Lead scoring", "Reasoned category"], example_workflows=["Form webhook → Qualifier → CRM Sync → Notifier"], **PRO),
        _e(key="crm_sync", name="CRM Sync", tagline="Push items to your CRM or sheet",
           description="Sends each item to an allowlisted REST API connection (CRM, Google Sheets via Apps Script, your backend).",
           category="sales", kind="http_action", icon="Plug", integrations=["rest_api"], required_config=["connections"],
           capabilities=["Templated JSON", "Host allowlist", "Response capture"], example_workflows=["Qualifier → CRM Sync"], **PRO),
        _e(key="support_assistant", name="Customer Support Assistant", tagline="Instant answers from your FAQ",
           description="Answers visitor questions from your FAQ dataset in real time, citing the matching entries.", category="support",
           kind="comparison_assistant", icon="LifeBuoy",
           config={"instructions": "Answer like a friendly support agent using only the FAQ entries. If the FAQ does not cover it, say so "
                                   "and suggest contacting support.", "max_records": 3, "greeting": "Hi! Ask me anything about our product."},
           capabilities=["Real-time answers", "Grounded in your FAQ", "Embeddable widget"], required_config=["dataset"],
           example_workflows=["Website widget → Support Assistant"], **PRO),
        _e(key="notifier", name="Notifier / Digest", tagline="Alerts and digests where your team is",
           description="Sends a digest or one message per item to Telegram, Slack, Discord, email or a webhook.", category="operations",
           kind="notifier", icon="Bell", integrations=MESSAGE_TARGETS, required_config=["connections"],
           capabilities=["Digest or per item", "Templates"], example_workflows=["Any workflow → Notifier"]),
        _e(key="report_builder", name="Report Builder", tagline="Weekly reports written for you",
           description="Summarises a run's items into a markdown report saved as content.", category="operations", kind="report_builder",
           icon="FileBarChart", model="writer", capabilities=["Executive summary", "Linked item list"],
           example_workflows=["Auditor → Report Builder → Email"]),
        _e(key="auto_publisher", name="Auto Publisher", tagline="Publish approved content everywhere",
           description="Delivers approved content to Next.js, WordPress, Ghost, webhooks, Telegram and LinkedIn.", category="publishing",
           kind="auto_publisher", icon="Send", integrations=PUBLISH_TARGETS, capabilities=["Approval-aware", "Signed webhooks", "Retries"],
           example_workflows=["Writer → SEO → Auto Publisher"]),
        _e(key="translator", name="Translator", tagline="Faithful translations in your voice",
           description="Translates items into another language without adding or dropping facts.", category="content",
           kind="persona_rewriter", icon="Languages", model="writer",
           config={"persona": "A faithful professional translator who keeps names, numbers and dates exactly.", "language": "Hindi",
                   "tone": "neutral", "instructions": "Translate faithfully. Do not add, remove or reinterpret facts.",
                   "include_source_link": True}, capabilities=["Any language", "Numbers kept exact"],
           example_workflows=["Writer → Translator → Publisher"], **PRO),
        _e(key="event_finder", name="Hackathon / Event Finder", tagline="Upcoming events with dates and prizes",
           description="Scrapes event listings and extracts dates, deadlines, mode, location, prizes, themes and eligibility.",
           category="research", kind="web_scraper", icon="Trophy",
           config={"mode": "ai", "extract_fields": HACKATHON_EXTRACT, "follow_links": True, "max_items": 20, "max_age_hours": 0},
           capabilities=["Listing scrape", "AI extraction of event fields"], required_config=["sources"],
           example_workflows=["Event Finder → Data Cleaner → Dataset Sync"]),
        _e(key="comparison_assistant", name="Comparison Assistant", tagline="Side-by-side answers over your data",
           description="Real-time Q&A and comparison tables over any dataset (colleges, products, plans).", category="assist",
           kind="comparison_assistant", icon="MessagesSquare", capabilities=["Fuzzy matching", "Winners per field", "Widget"],
           required_config=["dataset"], example_workflows=["Website widget → Comparison Assistant"], **PRO),
        _e(key="custom_ai_step", name="Custom AI Step", tagline="Your prompt, your output fields",
           description="Any task the catalogue does not cover: write a prompt with placeholders and define the fields to fill.",
           category="operations", kind="custom_llm", icon="Sparkles", capabilities=["Prompt templates", "Typed outputs"],
           example_workflows=["Anything → Custom AI Step → Dataset Sync"]),
    )
}
