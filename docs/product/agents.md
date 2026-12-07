# Agent guide

Every agent in the LayerFlow catalogue (31 agents, catalogue v2.1.0), in plain language.
Activate one from **Agents → Catalogue**, fill in the highlighted fields, press **Test**, then use it alone or in a workflow. Agents marked *SEO Room* or *Lead Room* are installed automatically with that room ([SEO Room](../rooms/seo-room.md), [Lead Room](../rooms/lead-room.md)).

> Generated from `config/catalog/agents.json` by `scripts/catalog_docs.py`. Edit the JSON, not this file.

| Category | Agents |
| --- | --- |
| SEO | [SEO Optimizer](#seo-optimizer) · [SEO Site Auditor](#seo-site-auditor) · [Broken Link Checker](#broken-link-checker) · [Keyword Researcher](#keyword-researcher) · [Keyword Picker](#keyword-picker) · [Published Content Monitor](#published-content-monitor) · [SERP Analyst](#serp-analyst) · [Internal Linker](#internal-linker) · [Rank Tracker](#rank-tracker) |
| Write & create | [Content Writer](#content-writer) · [Multi-format Creator](#multi-format-creator) · [Quality Gate](#quality-gate) |
| Images | [Open-License Image Finder](#open-license-image-finder) · [Image Alt-Text Writer](#image-alt-text-writer) |
| Research | [Research Analyst](#research-analyst) · [Fact Checker](#fact-checker) |
| Sales & leads | [Lead Qualifier](#lead-qualifier) · [CRM Sync](#crm-sync) · [Lead Finder](#lead-finder) · [Outreach Writer](#outreach-writer) · [Follow-up Writer](#follow-up-writer) |
| Collect data | [Smart Web Scraper](#smart-web-scraper) · [URL Collector](#url-collector) · [Site Crawler](#site-crawler) · [Page Change Watcher](#page-change-watcher) |
| Clean & save data | [Data Cleaner & Sorter](#data-cleaner-sorter) · [Dataset Saver](#dataset-saver) |
| Publish | [Auto Publisher](#auto-publisher) |
| Operations & alerts | [Report Builder](#report-builder) · [Alerts & Digest Sender](#alerts-digest-sender) · [Custom AI Agent](#custom-ai-agent) |

## SEO

<a id="seo-optimizer"></a>
### SEO Optimizer

**Make every post Google-ready.** (Free · SEO Room)

Writes the SEO title, meta description, clean URL slug, keywords and schema markup for each article so it shows up well on Google and social media.

- **Can do:** Title and meta rules, Slug, JSON-LD
- **Try:** Content Writer → SEO Optimizer → Auto Publisher
- Engine: `seo_optimizer`

<a id="seo-site-auditor"></a>
### SEO Site Auditor

**Get a prioritised SEO fix list for your site.** (Pro · SEO Room)

Crawls your website and lists every SEO problem (missing titles and descriptions, duplicate titles, missing H1, canonical, social tags, schema, slow or broken pages) with the fix for each.

- **Can do:** Technical and on-page checks, Prioritised fixes, Report saved
- **You fill in:** `site_url`
- **Try:** SEO Site Auditor → Report Builder → Alerts & Digest Sender
- Engine: `site_auditor`

<a id="broken-link-checker"></a>
### Broken Link Checker

**Fix broken links before visitors find them.** (Free · SEO Room)

Checks every link on your pages and lists the broken ones (404s, timeouts, redirects to nowhere) with the page they're on.

- **Can do:** Internal and external links, Status per link, Page where found
- **You fill in:** `site_url`
- **Try:** Broken Link Checker → Alerts & Digest Sender
- Engine: `site_auditor`

<a id="keyword-researcher"></a>
### Keyword Researcher

**Know what to write about next.** (Free · SEO Room)

Expands your topic into the questions and phrases people type into search engines (from free search suggestions), adds terms your competitors use, and groups them by intent.

- **Can do:** Search suggestions A–Z, Competitor terms, Grouped by intent
- **You fill in:** `seed_keywords`
- **Try:** Keyword Researcher → Content Writer → SEO Optimizer
- Engine: `keyword_researcher`

<a id="keyword-picker"></a>
### Keyword Picker

**One new keyword a day, never repeated.** (Free · SEO Room)

Takes the next unused keyword(s) from your Keywords list, passes them to the writer and marks them used, so every day's article targets a new search.

- **Can do:** Picks N records by status, Marks them used, Test runs only read
- **You fill in:** `dataset`
- **Try:** Keyword Picker → Researcher → SEO Writer → SEO Optimizer
- Engine: `dataset_picker`

<a id="published-content-monitor"></a>
### Published Content Monitor

**Know the same day when a post breaks or drops out of Google.** (Free · SEO Room)

Re-checks the articles published in the last 30 days on the live site: still online, indexable (no noindex), title and meta description intact. Sends a short good/bad report.

- **Can do:** Live status and redirects, noindex and robots checks, Title / meta checks, Score out of 100
- **Try:** Content Monitor → Report Notifier
- Engine: `content_monitor`

<a id="serp-analyst"></a>
### SERP Analyst

**Every article starts from the evidence, not a guess.** (Free · SEO Room)

Studies what already ranks for each keyword: reads the top results, the questions people ask and related searches, measures the competing pages (length, headings) and builds a brief with intent, target length, outline, FAQ and an angle. The writer follows the brief.

- **Can do:** Top results + People Also Ask + related searches, Reads and measures competitor pages, Intent and target length, Outline, FAQ and angle
- **You fill in:** `search_connection`
- **Needs a connection:** search_api
- **Try:** Keyword Picker → SERP Analyst → Researcher → SEO Writer
- Engine: `serp_analyst`

<a id="internal-linker"></a>
### Internal Linker

**Builds topical authority without a manual linking pass.** (Free · SEO Room)

Links each new article to your key pages and to articles you already published, like an SEO editor would. It only wraps words already in the text, never links the same page twice, never links an article to itself, and leaves headings, quotes, code and existing links alone.

- **Can do:** Key pages with anchor phrases, Links to published articles, Only wraps existing words, Capped links per article
- **Try:** SEO Writer → Internal Linker → SEO Optimizer
- Engine: `internal_linker`

<a id="rank-tracker"></a>
### Rank Tracker

**Know every morning what is working, what broke and what to write next.** (Free · SEO Room)

Compares the last 28 days with the 28 before: clicks, impressions, CTR and position, queries moving up or down, pages losing traffic, top-5 queries nobody clicks, and keywords stuck on page 2, which are added to your keyword backlog so the next articles target them.

- **Can do:** Real Search Console data, Winners, losers, decaying pages, Page-2 opportunities feed the keyword backlog, Low-CTR titles to rewrite
- **You fill in:** `connection`
- **Needs a connection:** search_console
- **Try:** Rank Tracker → Alerts & Digest Sender
- Engine: `rank_tracker`

## Write & create

<a id="content-writer"></a>
### Content Writer

**Publish fresh articles every day without writing from scratch.** (Free · SEO Room)

Turns collected stories or notes into original articles in your brand voice, using only facts from the sources it was given.

- **Can do:** Brand voice / persona, Grounded in sources, Length control
- **You fill in:** `persona`
- **Try:** News Discovery → Content Writer → SEO Optimizer → Auto Publisher
- Engine: `persona_rewriter`

<a id="multi-format-creator"></a>
### Multi-format Creator

**Post everywhere from one story.** (Pro)

Turns one story into an article, LinkedIn post, X thread, Instagram caption, Facebook post, newsletter blurb, WhatsApp message and short-video script, each following that platform's rules.

- **Can do:** 9 formats, Platform length rules, Hashtags where useful
- **You fill in:** `formats`
- **Try:** Content Writer → Multi-format Creator → Auto Publisher
- Engine: `multi_format`

<a id="quality-gate"></a>
### Quality Gate

**Keep your brand's quality bar automatically.** (Free · SEO Room)

Blocks or flags content that is too short or too long, uses banned phrases, repeats a recent post or mentions numbers not found in the source.

- **Can do:** Length and phrase rules, Duplicate check, Numbers vs source
- **Try:** Multi-format Creator → Quality Gate → Auto Publisher
- Engine: `quality_gate`

## Images

<a id="open-license-image-finder"></a>
### Open-License Image Finder

**Get a free, properly credited picture for every article.** (Free · SEO Room)

Finds pictures for your topics from open-license libraries first (Openverse and Wikimedia Commons), with the licence and the credit line ready to paste. Duplicates are removed by image hash.

- **Can do:** Openverse + Wikimedia Commons, CC0 / CC BY / public domain first, Credit line and licence link, Hash de-duplication
- **Try:** Content Writer → Open-License Image Finder → Auto Publisher
- Engine: `image_finder`

<a id="image-alt-text-writer"></a>
### Image Alt-Text Writer

**Make every image accessible and better for Google.** (Pro · SEO Room)

Writes short, accurate alt text and captions for images, which helps accessibility and SEO. It uses a vision model when one is installed; otherwise it writes from the page context and the existing caption.

- **Can do:** Vision model when available, Context-based fallback, SEO-friendly length
- **Try:** Image Scraper → Image Alt-Text Writer → Dataset Saver
- Engine: `image_finder`

## Research

<a id="research-analyst"></a>
### Research Analyst

**Get a researched brief with sources in minutes.** (Pro · SEO Room)

Give it a question or topic. It finds sources, reads them and writes a short research brief where every fact links to where it came from.

- **Can do:** Multi-source, Evidence with links, Refuses thin evidence
- **You fill in:** `question`
- **Try:** Research Analyst → Content Writer → SEO Optimizer
- Engine: `researcher`

<a id="fact-checker"></a>
### Fact Checker

**Publish with confidence, without embarrassing mistakes.** (Pro · SEO Room)

Checks the claims and numbers in each item against its sources and marks each one verified, unsupported or contradicted before anything is published.

- **Can do:** Numbers and claims, Verdict per claim, Flag or drop
- **Try:** Content Writer → Fact Checker → Auto Publisher
- Engine: `fact_checker`

## Sales & leads

<a id="lead-qualifier"></a>
### Lead Qualifier

**Call the best leads first.** (Pro · Lead Room)

Scores each new lead or enquiry using your rules and AI (budget, need, timeline, location), checks for duplicates and assigns it to the right person.

- **Can do:** Score and reason, Your rules + AI, Assignment
- **Try:** Webhook trigger → Lead Qualifier → CRM Sync → Alerts & Digest Sender
- Engine: `custom_llm`

<a id="crm-sync"></a>
### CRM Sync

**Every enquiry lands in your CRM automatically.** (Enterprise · Lead Room)

Sends each item to your CRM or internal system (Zoho, HubSpot, your own API) as a new lead or update, with fields mapped your way.

- **Can do:** Any JSON API, Field mapping, Allow-listed hosts only
- **You fill in:** `connections`
- **Needs a connection:** rest_api
- **Try:** Lead Qualifier → CRM Sync
- Engine: `http_action`

<a id="lead-finder"></a>
### Lead Finder

**A fresh list of relevant businesses with contact details every day.** (Free · Lead Room)

Searches phrases like 'dental clinics in Pune' through your search API (Brave, Serper or Google), keeps one website per company, skips directories and marketplaces, and reads each site's home and contact page for the business email, phone and social profiles it publishes.

- **Can do:** Official search APIs (no scraping of search engines), One lead per company, Emails, phones, socials from the company's own site, Respects robots.txt and rate limits
- **You fill in:** `queries`, `search_connection`
- **Needs a connection:** search_api
- **Try:** Lead Finder → Lead Qualifier → Save Leads → Outreach Writer
- Engine: `lead_finder`

<a id="outreach-writer"></a>
### Outreach Writer

**Personal outreach at scale without sounding like a template.** (Free · Lead Room)

Writes one short, honest email per lead using a real detail from their website and your offer. Every draft waits in Outreach for you to edit, approve or reject. Approved emails are sent from your own mailbox with an unsubscribe link, a daily cap and send pacing.

- **Can do:** One specific detail per lead, No invented facts or placeholders, Human review before sending, Unsubscribe, suppression list, daily cap, pacing
- **You fill in:** `offer`, `connection`
- **Needs a connection:** email_smtp
- **Try:** Lead Finder → Lead Qualifier → Outreach Writer
- Engine: `outreach_writer`

<a id="follow-up-writer"></a>
### Follow-up Writer

**Follow up on time without a spreadsheet.** (Free · Lead Room)

Finds emails sent a few days ago with no reply (and not unsubscribed). Pair it with an Outreach Writer set to step 2 to draft a short follow-up in the same thread.

- **Can do:** Skips replied and unsubscribed leads, Same email thread, Configurable wait
- **Try:** Follow-up Picker → Outreach Writer (step 2)
- Engine: `followup_picker`

## Collect data

<a id="smart-web-scraper"></a>
### Smart Web Scraper

**Turn any website list into a clean spreadsheet.** (Free)

Paste a website and describe the information you want in plain words (for example: product name, price, rating). It reads the pages, follows 'next page' links and returns clean rows. No coding or selectors needed.

- **Can do:** AI extraction from plain-language field names, Follows pagination, Respects robots.txt and rate limits, Works with RSS, sitemaps and JSON
- **You fill in:** `sources`, `extract_fields`
- **Try:** Scrape listings → Clean & sort → Save to dataset
- Engine: `web_scraper`

<a id="url-collector"></a>
### URL Collector

**Get the full list of product, article or event pages on a site.** (Free)

Collects links from pages, sitemaps and search results, keeps only the ones matching your pattern (like /product/ or /event/), removes duplicates and tracking junk, and hands them to the next agent.

- **Can do:** Sitemaps, pages and search, Include / exclude patterns, Canonical, de-duplicated URLs, Same-site or cross-site
- **You fill in:** `start_urls`
- **Try:** URL Collector → Smart Web Scraper → Dataset Saver
- Engine: `link_collector`

<a id="site-crawler"></a>
### Site Crawler

**Make a full inventory of your own or a competitor's website.** (Free)

Starts from a homepage or sitemap and visits pages up to the depth and limit you set, collecting each page's title, text, headings and links. Great as the first step for audits, research and content inventories.

- **Can do:** Depth and page limits, Sitemap seeding, Same-domain only, Page text and metadata
- **You fill in:** `sources`
- **Try:** Site Crawler → SEO Site Auditor → Report Builder
- Engine: `web_scraper`

<a id="page-change-watcher"></a>
### Page Change Watcher

**Get alerted when a price drops, a notice is posted or a date changes.** (Free)

Checks the pages you choose on a schedule (or just one part, like a price or a notice list) and reports only what changed since the last check, with before and after.

- **Can do:** Whole page or one element, Before / after diff, Ignores noise like dates and ads
- **You fill in:** `sources`
- **Try:** Page Change Watcher → Alerts & Digest Sender
- Engine: `page_watcher`

## Clean & save data

<a id="data-cleaner-sorter"></a>
### Data Cleaner & Sorter

**Turn a messy list into a clean, sorted one.** (Free)

Cleans any list: removes duplicates, keeps only what matches your rules (for example 'deadline after today'), sorts by date, number or name, and can sort items into categories with AI.

- **Can do:** Dedupe, Filter rules, Sort and limit, AI categories
- **Try:** Event & Hackathon Finder → Data Cleaner & Sorter → Dataset Saver
- Engine: `data_transform`

<a id="dataset-saver"></a>
### Dataset Saver

**Put collected data on your website automatically.** (Free · Lead Room)

Saves the items from earlier steps into a dataset (creating or updating records), which your website can show through the API or the WordPress table shortcode.

- **Can do:** Create or update by key, Field mapping, Source URL kept
- **You fill in:** `dataset`
- **Try:** Smart Web Scraper → Data Cleaner & Sorter → Dataset Saver
- Engine: `dataset_builder`

## Publish

<a id="auto-publisher"></a>
### Auto Publisher

**Publish everywhere with one approval.** (Free · SEO Room)

Publishes approved content to your connected website (Next.js, WordPress, Ghost) and channels (LinkedIn, Telegram, Slack…), and records every delivery.

- **Can do:** Many destinations, Approval first, Delivery history
- **You fill in:** `connections`
- **Needs a connection:** nextjs, wordpress, ghost, linkedin, telegram, webhook
- **Try:** Content Writer → SEO Optimizer → Auto Publisher
- Engine: `auto_publisher`

## Operations & alerts

<a id="report-builder"></a>
### Report Builder

**Get a daily summary you can forward to your boss.** (Free)

Turns what your agents found (leads, prices, changes, audits) into a clear report with highlights, numbers and next steps.

- **Can do:** Highlights and numbers, Markdown report, Saved as content
- **Try:** Change Detector → Report Builder → Alerts & Digest Sender
- Engine: `report_builder`

<a id="alerts-digest-sender"></a>
### Alerts & Digest Sender

**Get the important stuff on your phone.** (Free)

Sends a message for each important item, or one tidy digest, to Telegram, Slack, Discord, email or a webhook.

- **Can do:** Per item or digest, Many channels, Quiet when nothing changed
- **You fill in:** `connections`
- **Needs a connection:** telegram, slack, discord, email_smtp, webhook
- **Try:** Page Change Watcher → Alerts & Digest Sender
- Engine: `notifier`

<a id="custom-ai-agent"></a>
### Custom AI Agent

**Build your own agent for any task.** (Free)

Write instructions in plain English and choose the fields you want back. Use it for anything the other agents don't cover, like classifying, extracting, rewriting or scoring.

- **Can do:** Your instructions, Your output fields, Any industry
- **You fill in:** `prompt`
- **Try:** Any agent → Custom AI Agent → Dataset Saver
- Engine: `custom_llm`
