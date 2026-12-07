"""SEO Room: keyword research -> daily articles (researched, written, optimised, illustrated, checked) that wait for a
person to approve and schedule them -> publishing to the client's site -> a weekly site audit and a daily check of
what is published (what is good / what is bad).

Pipelines (see docs/rooms/seo-room.md for the full walkthrough):
  1. Keyword research (weekly)   Keyword Researcher -> Save Keywords                      fills the Keywords backlog
  2. Daily articles (daily)      Keyword Picker -> SERP Analyst -> Researcher -> SEO Writer -> Internal Linker -> SEO Optimizer -> Image Finder
                                 -> Quality Gate -> Website Publisher                     drafts wait in Content for review
  3. Site audit (weekly)         Site Auditor -> Report Notifier                          technical SEO issues
  4. Published content check     Content Monitor -> Report Notifier                       daily good / bad report
  5. Search performance (daily)  Rank Tracker -> Report Notifier                          real rankings; page-2 queries feed the backlog
"""

from __future__ import annotations

from app.rooms.base import DAY, WEEK, Room, field_

SEO_ROOM = Room(
    key="seo",
    name="SEO Room",
    tagline="Keywords to reviewed, scheduled articles on your site — plus daily health checks",
    description=(
        "A team of SEO agents for any website (Next.js, WordPress, Ghost or anything with a webhook). It researches the "
        "keywords people search, writes one researched article per keyword with SEO title, meta description, slug, schema and "
        "images, checks facts and quality, and puts every draft in your review queue. Nothing is posted until someone "
        "approves it; approved articles go to the next free publishing slot. Every week it audits the site, and every day it "
        "re-checks what was published and tells you what is good and what needs fixing."
    ),
    icon="Search",
    version="1.2.0",
    inputs=[
        field_("site_url", "Website", "text", default="", placeholder="https://client.com", help="Empty = the workspace domain."),
        field_("seed_keywords", "Topics / seed keywords", "string_list", default=[], placeholder="dental implants pune",
               help="What the business wants to rank for. The researcher expands each into real searches."),
        field_("brand_voice", "Brand voice", "textarea",
               default="A knowledgeable, friendly expert who explains things simply and honestly, without hype.",
               help="Who the articles sound like."),
        field_("audience", "Audience", "text", default="", placeholder="Small business owners in India"),
        field_("articles_per_day", "Articles per day", "number", default=1, min=1, max=10),
        field_("blog_path", "Blog path", "text", default="/blog", placeholder="/blog"),
    ],
    setup=[
        {"title": "Connect the website", "detail": "Integrations → add Next.js, WordPress, Ghost or Webhook. Approved articles publish there.",
         "link": "/connections"},
        {"title": "Connect a web search API (Serper recommended)",
         "detail": "Integrations → Web search API. The SERP Analyst uses it to see what ranks, then pick it in Agents → SERP Analyst.",
         "link": "/connections"},
        {"title": "Connect Google Search Console (real rankings)",
         "detail": "Integrations → Google Search Console (service account). Then pick it in Agents → Rank Tracker and switch on Workflows → SEO · Search performance.",
         "link": "/connections"},
        {"title": "Add seed keywords and run Keyword research once",
         "detail": "Agents → Keyword Researcher: list the topics. Then Workflows → Keyword research → Run.", "link": "/pipelines"},
        {"title": "Set publishing slots", "detail": "Settings → Workspace → Publishing slots (default 10:00 daily, one post per slot).",
         "link": "/settings/workspace"},
        {"title": "Review drafts every day", "detail": "Content → Drafts: edit, approve (goes to the next slot) or reject.", "link": "/content"},
        {"title": "Optional: send reports to Slack, Telegram or email",
         "detail": "Agents → Report Notifier → Send to. Without it, reports arrive in the bell.", "link": "/agents"},
    ],
    datasets=[{
        "name": "Keywords", "slug": "keywords", "key_field": "keyword",
        "description": "Keyword backlog. status = new (waiting), used (an article was written).",
        "fields": [field_("keyword", "Keyword"), field_("intent", "Intent"), field_("status", "Status"), field_("seed", "Seed"),
                   field_("source", "Source"), field_("words", "Words", "number"), field_("question", "Question", "boolean")],
    }],
    agents=[
        {"name": "Keyword Researcher", "kind": "keyword_researcher",
         "description": "Expands seed topics into real searches (free search suggestions) and groups them by intent.",
         "config": {"seed_keywords": "{{room.seed_keywords}}", "max_keywords": 60}},
        {"name": "Save Keywords", "kind": "dataset_builder",
         "description": "Adds new keywords to the backlog; keywords already used stay used.",
         "config": {"dataset": "@keywords", "source_mode": "pipeline_items", "update_existing": False}},
        {"name": "Keyword Picker", "kind": "dataset_picker",
         "description": "Takes the next unused keyword(s) from the backlog and marks them used.",
         "config": {"dataset": "@keywords", "count": "{{room.articles_per_day}}", "status_field": "status", "pick_value": "new",
                    "mark_as": "used", "title_field": "keyword"}},
        {"name": "SERP Analyst", "kind": "serp_analyst", "model": "writer",
         "description": "Studies what ranks for the keyword (top results, People Also Ask, competitor length and headings) and writes the content brief.",
         "config": {"search_connection": [], "top_pages": 5}},
        {"name": "Topic Researcher", "kind": "researcher",
         "description": "Reads the top sources for the keyword and builds a fact pack with citations.",
         "config": {"search": "google_news", "max_sources": 5, "max_facts": 12,
                    "focus": "What someone searching this wants to know: definitions, costs, steps, comparisons, pitfalls."}},
        {"name": "SEO Writer", "kind": "persona_rewriter", "model": "writer",
         "description": "Writes a long-form blog post from the research, targeting the keyword.",
         "config": {"persona": "{{room.brand_voice}}", "tone": "professional", "output_format": "blog_post", "target_words": 1200,
                    "audience": "{{room.audience}}", "seo_keyword": True, "include_source_link": False,
                    "instructions": "Use '## ' subheadings, short paragraphs, and a short FAQ at the end. Only use facts from the sources."}},
        {"name": "Internal Linker", "kind": "internal_linker",
         "description": "Links the article to your key pages and earlier articles, only by wrapping words already in the text.",
         "config": {"key_pages": [], "max_links": 5}},
        {"name": "SEO Optimizer", "kind": "seo_optimizer",
         "description": "SEO title, meta description, slug, keywords and BlogPosting JSON-LD.",
         "config": {"site_url": "{{room.site_url}}", "path_prefix": "{{room.blog_path}}", "brand_name": "{{workspace}}",
                    "schema_type": "BlogPosting", "max_keywords": 6}},
        {"name": "Image Finder", "kind": "image_finder",
         "description": "Finds openly licensed images (Openverse, Wikimedia) with credits and alt text.",
         "config": {"sources": ["openverse", "wikimedia"], "prefer_open_license": True, "exclude_unknown_license": True,
                    "max_images_per_item": 3, "alt_text": True, "min_width": 800}},
        {"name": "Quality Gate", "kind": "quality_gate",
         "description": "Length, numbers vs sources, banned phrases and duplicates. Problems are flagged for the reviewer.",
         "config": {"min_words": 600, "max_words": 3000, "check_numbers": True, "check_banned": True, "check_duplicates": True,
                    "on_fail": "flag"}},
        {"name": "Website Publisher", "kind": "auto_publisher",
         "description": "After approval, schedules the article into the next free publishing slot on your website.",
         "config": {"connections": [], "timing": "next_slot"}},
        {"name": "Site Auditor", "kind": "site_auditor",
         "description": "Crawls the site: titles, descriptions, headings, broken pages, canonicals, noindex, images.",
         "config": {"site_url": "{{room.site_url}}", "max_pages": 50, "use_sitemap": True, "checks": "all"}},
        {"name": "Content Monitor", "kind": "content_monitor",
         "description": "Re-checks articles published in the last 30 days: live, indexable, titles and meta intact.",
         "config": {"days": 30, "max_pages": 50}},
        {"name": "Rank Tracker", "kind": "rank_tracker",
         "description": "Daily search performance from Google Search Console: winners, losers, page-2 opportunities (added to the backlog), decaying pages.",
         "config": {"connection": [], "dataset": "@keywords", "add_opportunities": True, "days": 28, "min_impressions": 20, "brand_terms": []}},
        {"name": "Report Notifier", "kind": "notifier",
         "description": "Sends audit and daily reports (in-app by default; add Slack, Telegram or email).",
         "config": {"connections": [], "mode": "per_item", "template": "{{title}}\n{{summary}}\n{{url}}"}},
    ],
    pipelines=[
        {"name": "SEO · Keyword research", "description": "Weekly: find new keywords and add them to the backlog.",
         "steps": ["Keyword Researcher", "Save Keywords"], "trigger": "schedule", "every_minutes": WEEK},
        {"name": "SEO · Daily articles",
         "description": "Daily: next keyword → research → article → SEO → images → quality check. Drafts wait for approval.",
         "steps": ["Keyword Picker", {"agent": "SERP Analyst", "on_error": "continue"}, "Topic Researcher", "SEO Writer", {"agent": "Internal Linker", "on_error": "continue"}, "SEO Optimizer",
                   {"agent": "Image Finder", "on_error": "continue"}, "Quality Gate", "Website Publisher"],
         "trigger": "schedule", "every_minutes": DAY, "require_approval": True},
        {"name": "SEO · Weekly site audit", "description": "Weekly technical SEO audit of the website, sent as a report.",
         "steps": ["Site Auditor", {"agent": "Report Notifier", "on_error": "continue"}], "trigger": "schedule", "every_minutes": WEEK},
        {"name": "SEO · Search performance",
         "description": "Daily: real rankings and traffic from Search Console, what is up, what is down, and new keyword opportunities. Turn on after connecting Search Console.",
         "steps": ["Rank Tracker", {"agent": "Report Notifier", "on_error": "continue"}], "trigger": "schedule", "every_minutes": DAY, "enabled": False},
        {"name": "SEO · Published content check", "description": "Daily: what is good and what is bad on the articles already published.",
         "steps": ["Content Monitor", {"agent": "Report Notifier", "on_error": "continue"}], "trigger": "schedule", "every_minutes": DAY},
    ],
)
