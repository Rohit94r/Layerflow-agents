---
title: Technical SEO checks and what matters
description: What the site audit should look for and how to rank findings.
agents: [site_crawler]
---
- Indexability first: noindex, canonical pointing elsewhere, robots.txt blocks, 4xx/5xx pages, redirect chains, orphan pages. These stop a page ranking at all.
- Then on-page: one H1, unique title (50-60 chars) and description (130-150), image alt text, internal links to every important page, hreflang that points back.
- Core Web Vitals (field data when available): LCP 2.5 s or less, INP 200 ms or less, CLS 0.1 or less.
- Duplicate content: group by content fingerprint and recommend one canonical.
- Rank findings by impact: critical (cannot be indexed) before warnings (can rank but lose clicks) before notes. Every finding needs the page and the evidence.
- For AI search, check that search crawlers (Googlebot, OAI-SearchBot, Claude-SearchBot, PerplexityBot) are allowed and that the main text is in the raw HTML, not only JavaScript. Blocking training bots (GPTBot, ClaudeBot) is a licensing choice, not a search issue.
