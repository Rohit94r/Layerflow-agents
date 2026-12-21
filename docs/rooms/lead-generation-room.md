# Lead Generation Room

The Lead Generation Room (`leads`, defined in `config/teams/leads.yaml`) finds business contacts on public pages, keeps
the sentence each one came from, enriches and verifies them, scores them with fixed rules, prepares outreach and
reports. It sits beside the SEO Room and never touches it: activating it creates only its own agents, datasets and
workflows, and every table starts empty and fills from real runs. How agents are built is in
[../platform/harness.md](../platform/harness.md); the agent list is in [../platform/agents.md](../platform/agents.md).

Principles, all tested: rules decide, the model only writes words (a reason, an email, an answer) and its output never
changes a score, category or fact; agents reach the network and datasets only through registered tools; every send is a
gated effect that waits for a human approval; every row, run, event and setting belongs to one workspace.

## The agents (plain language)

| Agent | What it does |
| --- | --- |
| Lead Source Scout | Builds the list of public sources to read: your start pages, sources it already learned, web searches and, if you connected a maps provider, maps results. It can also scan public feeds for buying-intent posts (off by default). |
| Lead Finder | Reads those pages politely (robots.txt, rate limits), notes published business emails and phones with the sentence they were found in, and merges duplicates. |
| Lead Enricher | Normalises phone numbers, checks that an email's domain has a mail server, and fills missing facts from the company's own site, then a maps listing. A fact it cannot find stays empty and is listed as missing; every attempt is logged. |
| Lead Scorer & Router | Scores each lead with transparent rules (same input, same score), picks an owner by city, classifies business type, fit and buyer role, casualises names, and writes a one-line reason. Pushes to your CRM and alerts the team after approval. |
| Outreach Composer | Drafts welcome emails, A/B campaigns and proposals for the right leads. Sends or creates them only after approval. Can answer a lead's question from your saved knowledge (off by default). |
| Lead Report | Counts leads, sources, owners, enrichment coverage, outreach and pending approvals, and writes a short honest summary. |

Sub-agents: `source_discover`, `social_signal_scan`, `enrich_email`, `enrich_company`, `maps_enrich`, `classify_icp`,
`personalise_names`, `rag_answer`, `welcome_email_build`, `proposal_build`, `campaign_build`, `telegram_notify`,
`lead_report_build`, plus the shared `url_collect`, `page_fetch`, `lead_extract`, `ai_extract`, `reason_write`,
`crm_push`, `team_notify`, `report_summarize`.

Two of them are model-assisted but grounded. `social_signal_scan` uses no model: keywords and intent phrases such as
"looking for", "recommend", "any suggestions", "hiring" or "alternative to" decide high, medium or low intent, and only the
post link, title, snippet and platform are stored, never author names or profile data. `rag_answer` searches the workspace
memory (`brain.search`) and the model may answer only from the snippets found; the answer must cite one, may not add a
number or link that is not in it, otherwise the lead gets "no grounded answer".

## Workflows

| Workflow | Trigger | What happens |
| --- | --- | --- |
| Lead Desk | webhook (your website form) | Enrich, score, classify and personalise; CRM push and alert after approval; a welcome email draft that is sent only after approval. |
| Lead Finder | manual | Find, enrich, classify and score, report. CRM push and alerts are switched off: nothing is sent anywhere. |
| Lead Outreach | manual | Draft outreach for selected leads; after approval the campaign is created and emails and proposals go out; report. |
| Lead Intelligence | weekly | Refresh sources, scan intent feeds, report. |
| Lead Autopilot | manual | The whole chain without a pipeline approval. Every CRM push, notification, email, campaign and proposal still waits for its own approval, because no step switches an approval off. |

## Datasets

All are created empty when the room is activated and are never pre-filled: Leads, Lead sources, Enrichment log, Lead
classifications, Outreach campaigns, Outreach messages, Proposals, Intent signals and Lead generation reports. Agent
settings that name a dataset are filled in automatically.

## Approvals

Three external effects exist: `crm_push`, `notify` and `outreach` (emails to leads, outreach campaigns, proposals). Each is
asked about separately and each defaults to on (`approve_crm_push`, `approve_notify`, `approve_outreach` on the agent
that performs it); the room's quick settings can switch CRM and outreach approval off. A test run never sends anything.

## Connections (all optional)

| Connection | Used for |
| --- | --- |
| Maps provider (SerpApi, Google Places or Apify) | Maps searches and listing facts |
| SMTP email (Gmail works with an app password) | Welcome emails |
| Instantly | Creating A/B campaigns (created paused unless you ask to activate) |
| PandaDoc | Creating proposals from your template (drafts, not sent) |
| Telegram, Slack, other channels | Summary and hot-lead alerts |
| REST API | CRM push |

Setup details: [../integrations/lead-connections.md](../integrations/lead-connections.md). What was taken from open-source
lead-generation skills, and what was left out: [lead-gen-skill-research.md](lead-gen-skill-research.md).

## Honest limits

- No SMTP probing: email checks are syntax plus a DNS mail-server lookup. A "valid" result means the domain can receive
  mail, not that the mailbox exists.
- Public pages only: no logged-in scraping, no personal-profile scraping, no bypassing robots.txt or rate limits. Pages
  that block automated readers yield nothing and are noted, not worked around.
- Enrichment never invents data. Missing stays missing; a paid provider step is recorded as skipped until one is connected.
- Intent signals come only from public feeds you list (or a keyword web search); they are hints, not contacts.
- Instantly and PandaDoc are optional. Without them campaigns and proposals are saved as drafts for you to use elsewhere.
- Scores are rules, so they are only as good as the settings you give them (cities, industries, budget threshold).
- You are responsible for lawful outreach in your region; leads carry their basis for contact (public business contact or
  inbound enquiry) so you can see why each one is there.
