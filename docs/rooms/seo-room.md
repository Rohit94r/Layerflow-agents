# SEO Room

A small SEO team in one room: it **studies what ranks**, writes a **researched, linked, optimised article** with images for
every keyword, waits for **human review**, publishes into scheduled slots, then **measures real results** from Google Search
Console and feeds the winners and gaps back into tomorrow's work. Plus a weekly site audit and a daily check of what is live.

Code: [`apps/api/app/rooms/seo.py`](../../apps/api/app/rooms/seo.py) · Test: `tests/test_rooms.py`
(`test_seo_*`, `test_content_schedule_*`).

## What gets installed

**Dataset: Keywords** (key `keyword`). The backlog: `status` is empty/`new` (waiting) or `used` (an article was written).

**Workflows**

| Workflow | Trigger | Steps |
| --- | --- | --- |
| SEO · Keyword research | weekly | Keyword Researcher → Save Keywords |
| SEO · Daily articles | daily, **needs approval** | Keyword Picker → SERP Analyst → Topic Researcher → SEO Writer → Internal Linker → SEO Optimizer → Image Finder → Quality Gate → Website Publisher |
| SEO · Search performance | daily, **starts off** until Search Console is connected | Rank Tracker → Report Notifier |
| SEO · Weekly site audit | weekly | Site Auditor → Report Notifier |
| SEO · Published content check | daily | Content Monitor → Report Notifier |

**Agents**

| Agent | Engine | What it does |
| --- | --- | --- |
| Keyword Researcher | `keyword_researcher` | Expands seed topics into real searches (free Google/Bing suggestions, question forms, competitor terms) and tags intent (learn / compare / buy / find a site). |
| Save Keywords | `dataset_builder` | Adds new keywords to the backlog. `update_existing: false`, so keywords already used stay used. |
| Keyword Picker | `dataset_picker` | Takes the next *N* unused keywords (N = articles per day) and marks them `used`. Empty backlog = the run ends quietly. |
| SERP Analyst | `serp_analyst` | Searches the keyword through the **Web search API** connection (Serper gives the most), reads the top pages and measures them (length, H2/H3 outline), collects the questions people ask and related searches, works out search intent and a target length (median competitor +10%, clamped 700–2,200 words) and writes a **content brief**: angle, outline, FAQ, must-cover points. The writer follows it. Competitors are listed in the run report. If it fails, the article is still written without a brief. |
| Topic Researcher | `researcher` | Searches and reads the top sources for the keyword and builds a fact pack where every fact cites its source. |
| SEO Writer | `persona_rewriter` | Writes a ~1,200-word blog post in the brand voice from the research only, using the keyword in the title, first paragraph and a subheading (`seo_keyword: true`). Numbers missing from the sources are flagged. |
| Internal Linker | `internal_linker` | Links the article to your **key pages** (you list URL + anchor phrases) and to articles you already published. It only wraps words that are already in the text, skips the intro, headings, quotes, code and existing links, never links a page twice or the article to itself, and stops at 5 links. No model involved. |
| SEO Optimizer | `seo_optimizer` | Title tag (≤60 chars), meta description (140–158), slug, keywords and BlogPosting JSON-LD. Lengths are enforced in code. |
| Image Finder | `image_finder` | Openly licensed images from Openverse / Wikimedia with licence, credit line and alt text. If it fails the article continues without images. |
| Quality Gate | `quality_gate` | Length, numbers vs sources, banned "AI phrases", duplicates of recent content. Problems are flagged for the reviewer (not silently dropped). |
| Website Publisher | `auto_publisher` | Pauses the run until the reviewer acts. Approved articles are scheduled into the **next free publishing slot** (`timing: next_slot`) on the website connection(s). |
| Site Auditor | `site_auditor` | Crawls up to 50 pages (sitemap first): broken pages, titles, meta descriptions, canonicals, Open Graph, structured data, duplicates, thin content, broken links. Scored report. |
| Content Monitor | `content_monitor` | Re-checks articles published in the last 30 days at their live URLs (online, not `noindex`, title/meta/H1 intact) → "fine / needs attention" report with a score. |
| Rank Tracker | `rank_tracker` | Real data from **Google Search Console**: last 28 days vs the 28 before (clicks, impressions, CTR, position), queries that gained or lost ground, pages losing clicks (refresh candidates), top-5 queries with a poor CTR (rewrite title/meta), and **page-2 queries** (positions 8–20 with real impressions), which are added to the Keywords backlog as `new` so upcoming articles target them. Brand searches are ignored. No model, every number traces to Search Console. |
| Report Notifier | `notifier` | Sends the audit and daily reports. No channel picked = in-app notification (the bell). |

## Install

Dashboard → **Rooms** → SEO Room → Install (asks for website, seed keywords, brand voice, audience, articles per
day, blog path; all editable later in each agent). Or for a new client from the server:

```bash
docker compose -f docker-compose.yml exec api python -m app.cli create-client --name "Acme Dental" --domain acmedental.com --rooms seo
```

Installing again is safe: existing agents/workflows are kept as they are; only missing ones are created.

## Setup checklist (per client)

0. **Connect a web search API** — Integrations → *Web search API* (Serper.dev recommended: it returns People Also Ask and
   related searches; Brave and Google also work). Then Agents → **SERP Analyst** → pick it. Without it the articles are still
   written, just without a SERP-based brief.
1. **Connect the website** — Integrations: Next.js (see [integrations/nextjs.md](../integrations/nextjs.md)),
   WordPress (application password, [integrations/wordpress.md](../integrations/wordpress.md)), Ghost or a webhook.
   With no connection picked on the Website Publisher, articles go to every website connection of the workspace.
2. **Seed keywords** — Agents → Keyword Researcher; then Workflows → *SEO · Keyword research* → Run once.
3. **Publishing slots** — Settings → Workspace → Publishing slots (local times, e.g. `10:00`, `16:00`). One post per
   slot, so a week of approvals spreads out over the coming days.
4. **Daily review** — Content → Drafts. Each draft shows the article, SEO fields, images, quality flags and sources.
   *Approve* (goes to the next slot), *Schedule* (pick a time), *Edit*, or *Reject*. *Unschedule* returns a scheduled
   post to Approved.
5. **Connect Google Search Console** — Integrations → *Google Search Console*. In Google Cloud create a service account, enable the
   *Search Console API*, create a JSON key and paste it; then in Search Console → Settings → Users and permissions add the service
   account's e-mail (Restricted is enough). Enter the property exactly (`sc-domain:client.com` or `https://client.com/`) and press
   *Test*: it tells you exactly which e-mail to add if access is missing. Then Agents → **Rank Tracker** → pick it and switch on
   Workflows → *SEO · Search performance*.
6. Optional: Agents → **Internal Linker** → *Key pages*: `[{"url": "https://client.com/dental-implants", "anchors": ["dental implants"]}]`.
7. Optional: Agents → Report Notifier → Send to Slack/Telegram/email.

## The client's day

- Morning: the daily workflow has produced the day's draft(s) → a notification "waiting for approval".
- The client reviews in Content and approves → the post is scheduled and published at the slot time by the worker
  (retries on temporary errors; a failure shows on the post and in notifications).
- The daily published-content check reports anything that broke (page down, accidentally `noindex`, missing meta).
- Weekly: new keywords are added and the site audit report arrives.

## Limits and honest notes

- Keyword volumes are not available (free suggestions only); real demand shows up in Search Console once the site has
  impressions. A brand-new site has no Search Console data yet, so the Rank Tracker reports "no data" until it does.
- Search Console data lags about 3 days, and a new article needs weeks to settle, so judge results over the 28-day view.
- **Not built yet:** automatic content refresh (the Rank Tracker lists decaying pages, but a person re-runs the writer on them),
  backlink analysis and Core Web Vitals checks.
- The researcher's default search is Google News RSS, which suits topical keywords; for evergreen topics add fixed
  sources to the Topic Researcher or switch its search to DuckDuckGo.
- Articles are written by a local model (Qwen via Ollama); quality depends on the model size (see
  [setup/models.md](../setup/models.md)). Human review is the safety net — keep it on.
