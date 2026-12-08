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
