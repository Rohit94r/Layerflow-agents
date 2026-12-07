"""Lead Room: find companies that match the client's ideal customer, collect the business contacts they publish,
score them, save them and draft a personalised email for each, which waits for a person to approve it. Approved emails
go out through the client's own mailbox (SMTP) with unsubscribe links, a daily cap and pacing; replies stop follow-ups.

Pipelines (see docs/rooms/lead-room.md):
  1. Find & email leads (daily)  Lead Finder -> Lead Qualifier -> Fit Filter -> Save Leads -> Outreach Writer
  2. Follow-ups (daily)          Follow-up Picker -> Follow-up Writer
Both start paused: switch them on after the setup checklist (search API, mailbox, offer).
Sending rules live in app/platform/outreach.py; the review queue is /outreach in the dashboard.
"""

from __future__ import annotations

import json

from app.rooms.base import DAY, Room, field_

QUALIFIER_PROMPT = """IDEAL CUSTOMER: {{room.icp}}
WHAT WE OFFER: {{room.offer}}

COMPANY: {{title}}
WEBSITE: {{url}}
ABOUT: {{summary}}
FROM THEIR WEBSITE:
{{text}}

Score how well this company fits the ideal customer, using only what the website shows."""

LEAD_ROOM = Room(
    key="leads",
    name="Lead Room",
    tagline="Find relevant leads every day and send personal emails you approve",
    description=(
        "A team of agents that finds businesses matching your ideal customer (from search phrases like 'dental clinics in "
        "Pune' or a list of websites), reads their websites for the contact details they publish, scores each one for fit, "
        "saves them to your Leads list and writes a short personal email for each. You approve, edit or reject every email "
        "before it is sent from your own mailbox. Follow-ups go out a few days later unless the lead replied. Unsubscribe "
        "links, a suppression list, a daily cap and send pacing are built in."
    ),
    icon="Users",
    version="1.0.0",
    inputs=[
        field_("icp", "Ideal customer", "textarea", default="",
               placeholder="Independent dental clinics in Pune with their own website, 2–20 staff",
               help="Who is a good lead. The qualifier scores every company against this."),
        field_("offer", "What you offer", "textarea", default="",
               placeholder="We build appointment-booking websites for clinics; most clients get 20+ online bookings a month."),
        field_("queries", "Search phrases", "string_list", default=[], placeholder="dental clinic pune",
               help="Each phrase is searched through your Web search API connection."),
        field_("sender_name", "Sender name", "text", default=""),
        field_("sender_company", "Sender company", "text", default="{{workspace}}"),
        field_("min_score", "Minimum fit score (0–10)", "number", default=6, min=0, max=10),
    ],
    setup=[
        {"title": "Connect a web search API", "detail": "Integrations → Web search API (Brave, Serper or Google). Used to find companies.",
         "link": "/connections"},
        {"title": "Connect your mailbox", "detail": "Integrations → Email (SMTP) with your sending address. Use a domain with SPF/DKIM set up.",
         "link": "/connections"},
        {"title": "Set outreach rules", "detail": "Outreach → Settings: postal address (required in the footer), daily cap, send window.",
         "link": "/outreach"},
        {"title": "Check the agents", "detail": "Lead Finder (phrases), Lead Qualifier (ideal customer), Outreach Writer (offer, mailbox).",
         "link": "/agents"},
        {"title": "Run once, then switch the schedules on",
         "detail": "Workflows → Leads · Find & email → Run. Review drafts in Outreach, then enable both Leads workflows.", "link": "/pipelines"},
    ],
    datasets=[{
        "name": "Leads", "slug": "leads", "key_field": "email",
        "description": "Companies found by the Lead Room, with their public business contacts and fit score.",
        "fields": [field_("company", "Company"), field_("email", "Email"), field_("website", "Website", "url"), field_("phone", "Phone"),
                   field_("score", "Fit score", "number"), field_("reason", "Why they fit"), field_("linkedin", "LinkedIn", "url"),
                   field_("source_query", "Found by")],
    }],
    agents=[
        {"name": "Lead Finder", "kind": "lead_finder",
         "description": "Searches your phrases, keeps one website per company and collects published emails, phones and socials.",
         "config": {"queries": "{{room.queries}}", "search_connection": [], "max_leads": 25, "results_per_query": 10, "require_email": True}},
        {"name": "Lead Qualifier", "kind": "custom_llm", "model": "fast",
         "description": "Scores each company 0–10 against your ideal customer and says why.",
         "config": {"system": "You qualify B2B leads. Be strict and use only what the website shows; never guess.",
                    "prompt": QUALIFIER_PROMPT, "temperature": 0.1,
                    "output_fields": [{"key": "score", "label": "Fit score 0-10", "type": "number"},
                                      {"key": "reason", "label": "One sentence: why they fit or not", "type": "text"}]}},
        {"name": "Fit Filter", "kind": "data_transform", "description": "Keeps leads at or above the minimum score.",
         "config": {"dedupe_by": ["data.email"], "sort_by": "data.score", "sort_order": "desc",
                    "filters": json.dumps([{"field": "data.score", "op": "gte", "value": "{{room.min_score}}"}])}},
        {"name": "Save Leads", "kind": "dataset_builder", "description": "Adds the leads to your Leads list.",
         "config": {"dataset": "@leads", "source_mode": "pipeline_items", "update_existing": True}},
        {"name": "Outreach Writer", "kind": "outreach_writer", "model": "writer",
         "description": "Writes one short, personal email per lead. Drafts wait in Outreach for approval.",
         "config": {"offer": "{{room.offer}}", "sender_name": "{{room.sender_name}}", "sender_company": "{{room.sender_company}}",
                    "campaign": "leads", "step": 1, "tone": "professional", "max_words": 120, "review": True, "connection": []}},
        {"name": "Follow-up Picker", "kind": "followup_picker",
         "description": "Finds emails sent 4+ days ago with no reply (and not unsubscribed).",
         "config": {"campaign": "leads", "from_step": 1, "wait_days": 4, "max_items": 50}},
        {"name": "Follow-up Writer", "kind": "outreach_writer", "model": "writer",
         "description": "Writes a brief, polite follow-up in the same thread. Waits for approval too.",
         "config": {"offer": "{{room.offer}}", "sender_name": "{{room.sender_name}}", "sender_company": "{{room.sender_company}}",
                    "campaign": "leads", "step": 2, "tone": "friendly", "max_words": 70, "review": True, "connection": []}},
    ],
    pipelines=[
        {"name": "Leads · Find & email", "description": "Daily: find companies → qualify → save → draft personal emails for review.",
         "steps": ["Lead Finder", "Lead Qualifier", "Fit Filter", "Save Leads", "Outreach Writer"],
         "trigger": "schedule", "every_minutes": DAY, "enabled": False},
        {"name": "Leads · Follow-ups", "description": "Daily: draft one follow-up for leads who have not replied.",
         "steps": ["Follow-up Picker", "Follow-up Writer"], "trigger": "schedule", "every_minutes": DAY, "enabled": False},
    ],
)
