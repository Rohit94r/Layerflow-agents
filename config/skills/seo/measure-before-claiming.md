---
title: Measure first, then say a page is slow or broken
description: Field versus lab evidence for Core Web Vitals and other findings.
agents: [site_crawler, growth_advisor, seo_applier]
---
- Core Web Vitals are judged on real visits at the 75th percentile: LCP 2.5 s or less, INP 200 ms or less, CLS 0.1 or less. Field data (Search Console, CrUX) decides whether a page fails; a lab run only explains why.
- Without field or lab numbers, say "likely cause" and name the code you looked at. Do not state that LCP, INP or CLS is failing from source code alone.
- Common causes, in order: slow server response (over 800 ms), the largest image found late or not prioritised, render-blocking scripts and styles, content that only appears after JavaScript, images without width and height (layout shift), heavy click handlers (INP).
- A fix is not proven by a single lab number. Say "re-measure after the next real-visit data arrives". Never promise a rankings change: page experience is one signal among many.
- Report the source of every figure (Search Console, PageSpeed Insights lab run, own measurement) and the date.
