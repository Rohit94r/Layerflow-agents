---
title: City pages that rank without being doorway pages
description: Location pages, NAP, local schema and the swap test.
agents: [geo_location, blog_writer, seo_applier]
---
- One page per city you really serve. Swap test: if the city name can be swapped and the page still reads true, it is a doorway page. Keep at least 60% of every city page unique: the address and team there, local reviews, projects, prices, landmarks and questions people in that city ask.
- City in the title, the one H1 and the meta description. Name, address and phone (NAP) exactly as on the home page and Google Business Profile.
- A branch with an office: LocalBusiness (or its subtype) JSON-LD with its own @id, address, telephone, geo and opening hours, linked with branchOf to the Organization. No office there (service area): Service JSON-LD with areaServed naming the city, no fake address and no map.
- Link every city page from a /locations hub and the footer; BreadcrumbList Home › Locations › City. Show a "Last updated" date; list the pages in a location sitemap with lastmod.
- 30+ city pages: check uniqueness page by page. 50+: stop and get the owner's sign-off. Never invent addresses, reviews or prices: missing facts stay a TODO.
