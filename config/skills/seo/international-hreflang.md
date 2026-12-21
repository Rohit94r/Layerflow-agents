---
title: Languages and regions (hreflang) done right
description: Rules for multi-language and multi-country sites.
agents: [site_crawler, seo_applier]
---
- Only for sites that really publish the same page in more than one language or region. Single-language sites need no hreflang.
- Every language version lists all versions including itself (self-reference), and each version points back (return tags). Missing return tags are the most common error and make the whole set ignored.
- Codes: language in ISO 639-1 (en, hi, mr), optional region in ISO 3166-1 alpha-2 (en-IN, en-GB). Use x-default only for the page shown to people who match no language.
- Each version's canonical points to itself, never to another language. A cross-language canonical stops that version being indexed.
- Translate the main content, not only the menu: thin, machine-copied versions weaken the whole site. Do not redirect visitors by IP in a way that hides a version from crawlers.
- Put hreflang in one place (HTML head, HTTP header or sitemap) and keep it identical to the visible language switcher.
