---
title: Maps listings, then the business's own contact pages
description: From gmaps-leads: a listing gives the website; the website gives the contacts.
agents: [lead_maps_finder, lead_enricher]
---
- A map listing gives name, address, phone and website. The business's own website then gives the email: read the home page and at most five contact-type pages on the same host, in this order: /contact, /contact-us, /about, /about-us, /team, /our-team, /leadership, /management, /people, /staff.
- Skip mailto-less pages, anchors and other hosts. Ignore noreply, privacy, abuse and webmaster mailboxes.
- Identity of a place is its name plus address (or its listing id): a place is never saved twice.
- Match a listing to a lead only when the company names match word for word; no match means nothing is filled.
- Source: adapted from the `gmaps-leads` skill(s) of aiagentwithdhruv/skills (MIT, (c) 2026 Dhruv Tomar). Rules re-written for Aentazo; no script or key is used.
