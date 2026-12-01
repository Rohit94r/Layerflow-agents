# Aentazo: product overview

> **In one line:** Aentazo is one self-hosted install that gives every provider you work with (a college portal, an
> agency, a local business) its own rooms of AI agents: an SEO team and a lead team that do real work on the
> provider's website, explain what they are doing, ask before acting, and learn from feedback.

## The problem

Providers need the same work done every week: find what people search for in each city, write pages and posts that
are actually useful, keep titles, descriptions and structured data correct, link pages properly, publish, check the
live page, and answer every enquiry fast. Agencies do it by hand (slow, expensive), and chat bots cannot do it at
all, because they don't fetch live data, keep records, publish or follow rules.

## What a provider gets

| Room | Agents (each a small team of sub-agents) | Outcome |
| --- | --- | --- |
| **SEO Room** (flagship) | Site Crawler & Auditor · Keyword & Locale Engine · Topic Finder · SEO Blog Writer · Image Finder & Inserter · SEO Applier · Schema & Structured Data · Internal Linking · Publisher & Verifier · SEO Growth Advisor | A keyword map for every city × course, one page per cluster and only where real local data exists, evidence-backed articles with licensed images, correct metadata and JSON-LD, internal links, publishing after approval, live verification and a prioritised next-steps report |
| **Lead Room** | Lead Finder & Enricher · Lead Scorer & Router | Public-source leads plus every website enquiry scored by fixed rules (same input, same score), routed to the right person, pushed to the CRM after approval |
| **Quality Desk** | Quality & Fact Gate | Nothing invented, copied or unfinished goes live |
| **Content Studio** | Web Scraper | Public pages, feeds and fields turned into clean, sourced records |
| **Client Desk** | Client Onboarding · Review & Approval Assistant | A proposed setup read from the provider's own website, and one queue of everything waiting for a decision |

Every room is animated: each agent is a character at a desk, and its speech bubble shows what it is really doing in
the current run. Click an agent to watch its sub-agents pass the work along. When nothing is running, a clearly
labelled walkthrough explains the team.

## Why it can be trusted

- **Rules first, model second.** Counting, scoring, validation and the SEO checklist are code; the model only writes
  and explains.
- **A harness around every agent:** an allowlist of tools, budgets checked before each call, retries, checkpoints,
  typed contracts and a full event log of every tool and model call.
- **Humans approve effects.** Publishing, CRM pushes, notifications and code changes wait for a person (code changes
  always do).
- **No invented data.** Every room starts empty and fills from real runs. The only sample is CollegeApplier, which
  is opt-in and labelled SAMPLE.
- **Isolation.** Each provider's data, credentials, memory and history are separate.

## It gets better with use (the brain)

The workspace brain gives agents bounded memory, reusable skills, a chat agent per room ("why was this page held
back?") and a learning loop: a reviewer's rejection reason becomes a lesson the next run follows.
See [platform/brain.md](../platform/brain.md).

## How it connects

API keys, signed webhooks, SDKs (TypeScript and Python), Next.js and WordPress kits, an embed widget, an optional MCP
adapter, and channels (Telegram, Slack, Discord, email, Ghost, CRM / REST APIs). See [integrations](../integrations/README.md).

## Where it runs

Your PC for development (local Ollama + Neon). A Hostinger KVM 4 VPS for production (Docker + Ollama + Neon). A GPU
host or another model provider can be added later as a configuration change.

## Honest limits

- No ranking guarantees. Aentazo reports coverage, freshness, internal links and measured results, never promised
  positions.
- CPU models are slow: an article takes 6–15 minutes on a KVM 4. The rooms show the work while it happens.
- Lead finding uses public business pages only, and robots.txt is always respected. There is no login bypass and no
  personal-data harvesting.
- Agents never publish what a human has not approved, unless the provider explicitly turns that approval off for
  that effect.
