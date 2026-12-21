---
title: Clean, comparable records
description: Normalise extracted fields so records can be compared and filtered.
agents: [web_collector]
---
- Dates in ISO format (YYYY-MM-DD); prices as a number plus currency code; units spelled out once (km, kg, INR).
- Names and places in their official spelling; trim marketing words from product names.
- Lists (features, tags) as short items, no sentences.
- When two sources disagree, keep both values with their sources instead of choosing one.
