# Web Scraper Room and Image Room

Two rooms for work that should run all day without supervision. Both follow the harness rules: deterministic first, every request
through `call.tool()` (robots.txt, per-domain rate limits, size cap and SSRF guard of the shared fetcher), every record keeps its source
URL, every external effect goes through `call.gate()`. They start empty: nothing is crawled until you give them pages.

## Web Scraper Room (`config/teams/scraper.yaml`)

| Agent | What it does | Steps |
| --- | --- | --- |
| Deep Crawler (`deep_crawler`) | Breadth-first crawl from start URLs and/or the sitemap. Settings: `max_depth` (default 2, max 5), `max_pages` (100, max 2000), `same_site`, include/exclude patterns, `follow_pagination` (rel=next, "Next", `?page=N+1`, followed at the depth of the list), `use_sitemap`. One record per page tried: url, depth, status, title, h1, meta description, words, links out, found on, fetched at, content fingerprint, duplicate of, error. robots.txt refusals are recorded as blocked, never fetched | `@self` |
| Structured Extractor (`field_extractor`) | Pages to rows. CSS rules (`selectors`: `field \| selector \| attr \| many`, or a JSON array), `row_selector` for repeated elements, then the page's own JSON-LD / microdata / Open Graph. The model (`ai_extract`, field names in `extract_fields`) runs only for fields still empty and its value is kept only if the page text shows it. `key_field` picks the row key | `url_source`, `page_fetch`, `html_extract`, `selector_extract`, `ai_extract`, `@self` |
| Change Watcher (`change_watcher`) | Re-reads watched pages (`start_urls`, or the URLs of `source_dataset`), compares text blocks, headings, title and price-like numbers with the stored snapshot. First run = baseline (no changes). `watch_selector`, `ignore_patterns`, `min_changed_lines` cut noise. A 404/410 is a one-time "removed" change; timeouts are not changes. Notification is an external effect and waits for approval | `url_source`, `page_fetch`, `@self`, `change_notify` |
| Competitor Content Watch (`competitor_watch`) | Reads competitor feeds (discovered or guessed paths) and sitemaps (`include_patterns`, else /blog/, /news/, a year), finds posts not seen before. Baseline run: topics only from posts newer than `topic_days`. Each new post becomes a row in `scraper-competitor-topics` | `@self` |

Workflows: **Crawl and extract** (manual), **Change watch** (every 360 min), **Competitor watch** (every 1440 min). Scheduled workflows
start paused until the room is set up.

Datasets: `scraper-crawl-pages`, `scraper-extracted-rows` (key field `key`), `scraper-watched-pages` (snapshots; the text is stored
compressed in `snapshot`), `scraper-page-changes`, `scraper-competitor-posts`, `scraper-competitor-topics`.

**Feeding the SEO room.** `scraper-competitor-topics.keyword` holds the cleaned post titles. Point the Topic Finder's `search_queries`
at them (copy the topics, or read the dataset in a later step); nothing in the SEO room reads this dataset automatically yet.

## Image Room (`config/teams/images.yaml`)

| Agent | What it does | Steps |
| --- | --- | --- |
| Image Collector (`image_collector`) | Images of the pages you list / the sitemap / a dataset: `<img src/srcset/data-src>`, `<picture>`, og:image, twitter:image, rel=image_src, optional inline CSS backgrounds. Per image: absolute URL, page, alt, title, declared size, format (URL, then content type), bytes and status from `image.probe` (headers only), perceptual-hash near-duplicates (`dedupe_visual`), licence hint. A licence is recorded only if the page states it (rel=license, a Creative Commons link, or a licence link inside the image's own `<figure>`) and the record says whether it covers the image or the page. `download_to_media` copies an image only if it is on your own site (`site_url`, workspace domain, `own_domains`) or openly licensed by a licence that covers it | `url_source`, `page_fetch`, `@self` |
| Image SEO Auditor (`image_seo_auditor`) | Audits the images of your own site: missing / empty / filename-like / generic / too long / keyword-stuffed alt, missing width/height, eager loading below the fold and lazy first image, legacy format, oversized files (`max_image_kb`), non-descriptive file names, broken images. Severity (critical / major / minor / ok) and a concrete fix per image. Missing or poor alt gets a suggestion from `alt_text_write` (the text model cannot see the picture: review it). Report via `call.output("report", …)` | `url_source`, `page_fetch`, `image_audit`, `alt_text_write`, `@self` |

Workflows: **Collect images** (manual), **Image SEO audit** (weekly). Datasets: `images-library`, `images-audit`.

## New building blocks

Sub-agents: `url_source` (which pages to read), `selector_extract` (rules and structured data), `change_notify` (gated notification),
`image_audit` (image rules). Tool: `image.probe` in `aentazo/harness/tools.py` (backed by `Fetcher.probe`: HEAD, else a 1-byte ranged
GET; same SSRF guard, robots.txt check and rate limit as a page fetch). Libraries: `aentazo/scraper/` (text and change detection, selector
rules, discovery, posts, image extraction and rules). Test sites: `apps/api/tests/fixtures/scraper_site.py`.

## Limits

Pages are fetched as static HTML: JavaScript-rendered content is not seen. A crawl is one step: if the worker dies mid-crawl the step
restarts (records already flushed to the dataset stay). Sitemap-only competitor posts have no date unless their page states one.
