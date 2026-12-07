# Lead Room

Finds companies that match the client's ideal customer, collects the business contacts they publish on their own
websites, scores them, saves them, and drafts a short personal email for each. **Every email waits for a person to
approve it.** Approved emails are sent from the client's own mailbox with an unsubscribe link, a daily cap and send
pacing; follow-ups go out a few days later unless the lead replied.

Code: [`apps/api/app/rooms/leads.py`](../../apps/api/app/rooms/leads.py), sending rules in
[`apps/api/app/platform/outreach.py`](../../apps/api/app/platform/outreach.py) · Test:
`tests/test_rooms.py::test_lead_room_*`, `test_outreach_*`.

## What gets installed

**Dataset: Leads** (key `email`): company, email, website, phone, fit score, reason, LinkedIn, the search phrase that
found it.

**Workflows** (both installed **paused** — switch them on after the setup checklist)

| Workflow | Trigger | Steps |
| --- | --- | --- |
| Leads · Find & email | daily | Lead Finder → Lead Qualifier → Fit Filter → Save Leads → Outreach Writer |
| Leads · Follow-ups | daily | Follow-up Picker → Follow-up Writer |

**Agents**

| Agent | Engine | What it does |
| --- | --- | --- |
| Lead Finder | `lead_finder` | Searches each phrase ("dental clinics in Pune") through the **Web search API** connection (Brave, Serper or Google Programmable Search — official APIs, no scraping of search engines). Keeps one homepage per company; drops directories/marketplaces/social networks (Justdial, IndiaMART, Yelp, LinkedIn…) and excluded domains. Reads the homepage + contact/about page (robots.txt and rate limits respected) for public emails, phones and social profiles. Prefers role addresses (info@, hello@, contact@) on the company's own domain. No model is used. |
| Lead Qualifier | `custom_llm` | Scores each company 0–10 against the ideal customer, using only what its website shows, with a one-line reason. |
| Fit Filter | `data_transform` | Keeps leads at or above the minimum score (default 6), de-duplicates by email, sorts best first. |
| Save Leads | `dataset_builder` | Upserts into the Leads dataset. |
| Outreach Writer | `outreach_writer` | One plain-text email per lead (≤120 words): one true detail from the lead's site, the client's offer, one question as call to action, signed by the sender. No invented facts, prices or client names, no placeholders, no links (checked in code; bad drafts are repaired or dropped). Skips leads without email, below the score, on the suppression list, or already emailed in this campaign step. Drafts go to **Outreach** with status *To review*. |
| Follow-up Picker | `followup_picker` | Picks step-1 emails sent ≥4 days ago with no reply, no later step and not suppressed. |
| Follow-up Writer | `outreach_writer` (step 2) | A brief, polite follow-up (≤70 words) with "Re:" subject, sent in the same email thread. Also waits for approval. |

## Install

Dashboard → **Rooms** → Lead Room → Install (asks for ideal customer, offer, search phrases, sender name/company,
minimum score). Or:

```bash
docker compose -f docker-compose.yml exec api python -m app.cli create-client --name "Acme" --domain acme.com --rooms leads
```

## Setup checklist (per client)

1. **Web search API** — Integrations → *Web search API*. Brave Search API, Serper.dev or Google Programmable
   Search (needs a Search engine ID, `cx`). Press *Test*. Then Agents → Lead Finder → pick it.
   (Alternatively list seed websites in the Lead Finder instead of search phrases.)
2. **Mailbox** — Integrations → *Email (SMTP)* with the client's sending address (Gmail/Outlook need an app
   password). Use a domain with SPF, DKIM and DMARC configured, ideally a separate sending subdomain, and warm it up
   (start with a low daily cap). Then pick it in **both** Outreach Writer and Follow-up Writer.
3. **Outreach settings** — Outreach → Settings: **postal address** (printed in every footer; required by
   anti-spam laws), daily cap (≤ server `OUTREACH_DAILY_CAP`, default 200), minimum gap between emails (default 90 s),
   send window (default 09:00–18:00 workspace time).
4. **Check the agents** — Lead Finder (phrases, max leads), Lead Qualifier (ideal customer is in its prompt),
   Outreach Writer (offer, call to action, tone).
5. **Run once** — Workflows → *Leads · Find & email* → Run. Review the drafts in Outreach. When happy, enable both
   Leads workflows (Workflows → toggle).

## Daily operation (Outreach page)

- **To review**: read, edit subject/body, *Approve* (or bulk approve) or *Reject*. Approved emails get a paced send
  time inside the window and are sent by the worker; *Unschedule* pulls one back before it goes.
- **Sent** / **Replied**: when a lead replies, press *Mark replied* — this stops follow-ups to that lead.
- **Suppressions**: anyone who clicks unsubscribe is added automatically and every unsent email to them is cancelled.
  Add addresses or whole domains (`@competitor.com`) by hand. Only admins can remove an entry.

## Safeguards built in

| Safeguard | Where |
| --- | --- |
| Human approval before any email (default `review: true`) | `outreach_writer.py`, Outreach page |
| One-click unsubscribe link in the body + `List-Unsubscribe` / `List-Unsubscribe-Post` headers (RFC 8058); signed token, no login | `outreach.py`, `GET/POST /api/public/v1/unsubscribe` |
| Suppression list (addresses and @domains), checked when drafting and again right before sending | `outreach.py` |
| Daily cap per workspace, capped by the server limit; over-cap emails move to the next day | `run_email_send` |
| Pacing (minimum gap) and a send window in the workspace timezone | `next_send_time` |
| Never the same campaign step twice to one address (unique constraint) | `OutreachMessage` |
| Replied leads get no follow-ups; follow-ups thread under the first email (`In-Reply-To`) | `followup_picker.py`, `_thread_headers` |
| Only publicly published business contacts; robots.txt respected; directories skipped | `lead_finder.py` |
| Every send is audited | audit log `outreach.sent` |

## Limits and honest notes

- **Replies are marked by hand.** There is no IMAP inbox reading yet, so replies and bounces are not detected
  automatically. Ask clients to mark replies (and add bounced addresses to suppressions).
- No open/click tracking (by design: plain-text, no tracking pixels).
- The client is the sender and is responsible for complying with the laws that apply to them (e.g. CAN-SPAM,
  GDPR/PECR for EU/UK recipients, India's DPDP Act). B2B, role addresses, a clear offer, a postal address and
  honoured unsubscribes are the minimum; some countries require prior consent for cold email.
- Search API keys are the client's (or yours, per client); costs depend on the provider's plan.
