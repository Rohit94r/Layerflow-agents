---
title: Structured data that matches the page
description: Which schema to add and what never to mark up.
agents: [schema_agent]
---
- Mark up only what is visible on the page. Never add FAQ, review or rating schema for content the reader cannot see.
- Articles get Article/BlogPosting with headline, author, datePublished, dateModified, image and publisher. Add BreadcrumbList for hierarchy and FAQPage only for a real FAQ section.
- Keep values identical to the page (same headline, same dates). Validate the JSON before publishing.
