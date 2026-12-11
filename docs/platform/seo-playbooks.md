# SEO playbooks and what the SEO room learned from claude-seo

The SEO room's agents are trained in three ways: **code** (deterministic rules), **playbooks** (short procedures injected
into each agent's prompt) and **Search Console data** (real demand). This page lists what came from where.

## Ideas adapted from claude-seo (MIT)

[claude-seo](https://github.com/AgriciDaniel/claude-seo) by AgriciDaniel is MIT-licensed
(Copyright (c) 2026 agricidaniel). We read its skills and adapted ideas and a phrase table into our own agents and
playbooks; no code was copied verbatim. Its MIT notice applies to those adapted ideas:

> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
> documentation files, to deal in the software without restriction, subject to the copyright and permission notice being
> included in all copies or substantial portions of the software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF
> ANY KIND.

| claude-seo skill | What we took | Where it lives |
| --- | --- | --- |
| seo-content (draft cleanup, E-E-A-T, who/how/why) | Invisible-character removal and the AI-filler phrase table; evidence-first writing | `aentazo/seo/polish.py` → **Draft Polisher**; playbook `evidence-first-writing` |
| seo-geo (AI search) | Which crawler governs which claim, server-rendered text, citability signals, "GEO is still SEO", llms.txt carries no weight | `aentazo/seo/geo.py` → **AI-Search Readiness Auditor**, **Answer-Engine Checker**; playbook `answer-engine-ready` |
| seo-content-brief | Intent → article type and section pattern, keyword placement, meta length targets, information gain, website-relevance rule | **Content Brief Builder**; playbook `information-gain` |
| seo-cluster / seo-programmatic | Hub-and-spoke linking, cannibalisation rule, scaled-content quality gates (unique share, batches) | playbooks `search-intent-and-clusters`, `scaled-content-quality` |
| seo-schema | Retired and active schema types; mark up only what is visible | playbook `structured-data-honesty` |
| seo-technical / seo-images | Check order, Core Web Vitals thresholds, image rules | playbooks `technical-site-checks`, `image-seo` |
| seo-local / seo-sitemap | Swap test and 60% unique content for city pages, 30/50 location-page gates, LocalBusiness `@id` + `branchOf`, service-area businesses use `areaServed` and no map, location sitemap with lastmod | `aentazo/seo/geopages.py` → **Location & Geo SEO Manager**; playbook `local-city-pages` |

Not adopted: SERP scraping, paid data APIs and backlink tools (they need paid or scraped sources); our room uses your own
site, news sources and your Search Console data instead.

## How playbooks reach the agents

`config/skills/seo/*.md` are copied into the workspace brain as skills when the room is activated (see
`harness/install.py: seed_playbooks`). Each names the primary agents it applies to. Rules:

- An owner's edits are never overwritten; a skill the owner archived stays archived.
- An unedited built-in playbook is updated automatically when we improve it (version note "Built-in playbook update").
- Skills are injected into the agent's system prompt (up to 6,000 characters per agent) next to workspace memory.

## The SEO room pipeline now

Content Team: Search Console Analyst → Topic Idea Finder → sources → ranking → evidence → **Brief Builder** → outline →
**Headline Writer** → sections → **Draft Polisher** → claim verification → **Answer-Engine Checker** → images →
metadata → JSON-LD → links → quality gate → publish (approval) → live verification → growth report.

Site Team: crawl → **AI-Search Readiness Auditor** → audit → metadata fixes → structured data → internal links → report.

## Location pages, brand kit and pictures (December 2026)

- **Location & Geo SEO Manager** (`geo_location`, side step of every SEO workflow): finds city pages in the sitemap, checks
  each one (city in title / H1 / meta, local JSON-LD, NAP, map or geo, length, freshness, doorway duplicates), plans the
  missing ones behind the doorway guard (ready only for cities the client serves or has an office in; metros and big
  cities of the home state stay suggestions), writes `sitemap-locations.xml` with lastmod and one prompt for the
  client's coding agent. Rows go to the `seo-locations` dataset. Not city-based and no cities named: skipped with the reason.
- **Brand kit** (`seo/brand.py`): onboarding reads colours (theme-color, CSS variables, most used colours), fonts (Google
  Fonts, font-family), logo, emails, phones, socials, address and geo from the site and its own CSS, plus the site's own
  described pictures (image library). Saved in the business profile with the questionnaire answers.
- **Pictures** (`seo/imagematch.py`, `image_search`): the client's own photo when its description fits the slot, else
  stock photos (Openverse, Wikimedia; Pexels / Unsplash when `PEXELS_API_KEY` / `UNSPLASH_ACCESS_KEY` are set) scored
  against the slot's words (below `min_relevance` = rejected), else the branded template (`seo/brandimage.py`, tool
  `image.render`: brand colours, heading font, logo, section title, 1200×630, same layout every time).
- **Fix-it prompt** (`seo/fixprompt.py`, `GET /teams/{key}/fix-prompt`, also in the onboarding proposal): every open page
  and city fix as one platform-aware prompt for Claude Code / Cursor / a developer. Built from saved rows only.
