---
title: Email checks without probing mailboxes
description: DNS only, grade the risk.
agents: [lead_email_verifier, lead_enricher]
---
- A mail server on the domain (MX) only means the domain can receive mail. Never probe a mailbox over SMTP.
- Risk: high = no mail server, invalid or disposable; medium = not checked, role mailbox (info@, sales@) or free webmail; low = company mailbox with a mail server. Never email high.
- A role mailbox (info@) is a valid business contact; say so, do not hide it.
