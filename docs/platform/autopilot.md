# Autopilot, Fleet and "What changed on your website"

How rooms work around the clock, how to see everything that is running, and how to see exactly what the agents
added to the client's website.

## Autopilot (24/7)

Every room page has an **Autopilot** card, and the **Fleet** page has one switch per room. With no workflows chosen, the
switch runs the room's **autopilot workflow** (`autopilot: true` in the team file) when it has one, and switches off
other workflows a previous room-wide autopilot left looping; otherwise every workflow.

### Any kind of website

Rooms no longer assume a college site. `seo/profile.py` (rules) plus a one-line model summary build a business
profile: site type, what it offers, audience, subjects and a feature list (`city_pages`, `course_pages`, `local_facts`,
`topic_blogs`, `product_pages`, …), each with a plain reason. City and course features are on only for a city-based
business. Onboarding and *Set up from my website* show it; a non-city site is reported as configured, not "missing
cities". `harness/context.py` adds the profile as a BUSINESS PROFILE block to every agent's system prompt. On deploy,
`sync_installed_rooms` inserts new side steps (like *Understand your business*) into workflows a workspace already
has and gives package agents tools their newer version uses.

### SEO Autopilot (website to published blog, no approval)

`seo_autopilot` in `config/teams/seo.yaml` does the whole job in one run, and nothing waits for a person:

| # | Step | Notes |
| --- | --- | --- |
| 0 | Understand your business (Business Understanding) | side step: reads the site, decides its type (product, shop, local business, college, agency, blog) and which features fit, saves the profile (`tenant.settings.business_profile`); every agent prompt then carries it |
| 1 | Audit your website (Site Crawler & Auditor, 60 pages) | side step: saves the audit and AI-search readiness, the next step gets the run input |
| 2 | Check your competitors (Competitor Content Watch) | side step: new competitor posts become topic ideas (room setting *Competitor websites*) |
| 3 | City keywords (Keyword & Locale Engine) | a site with no cities / courses is not an error: city planning is skipped with the reason, and blogs are planned from the business's subjects |
| 4 | Find trending topics (Topic / Blog Finder) | backlog, Search Console, RSS, Google News (then the last year, then the whole web via SearXNG), competitor topics |
| 5–9 | Write, images, SEO tags, JSON-LD, internal links | |
| 10 | AI editor: publish or hold (Quality & Fact Gate) | step override `rubric_blocks: true`: the rules AND the model's score (≥ 3/5) decide |
| 11 | Publish and check the live page (Publisher & Verifier) | step override `approve_publish: false` |
| 12 | Report (Growth Advisor) | |

Step options used here: `side_step: true` (the step's output is saved by the step, the next step receives the same items
this step received) and per-step `overrides` (settings for that workflow only), both available to any workflow.

The room shows **Your blog posts** (picture, Posted / Not posted and why, *Read the blog* opens the full article with its
images) and **What we did** (`GET /api/v1/teams/{room}/report`: each step of the latest run in plain words, what was
posted or held and why, and the written report).

| Mode | What it does |
| --- | --- |
| Continuous | Runs the room's workflows again a set time **after each run ends** (default 30 minutes). A run that takes 2 hours is followed by a 30-minute rest, never by a second run on top of it. |
| Fixed schedule | Runs on the clock (every 15 minutes … weekly). A slot is skipped while the previous run is still busy. |

Safety rules that stay on with autopilot:

- Everything that changes the website (publish, code patch, CRM push, notify) still waits for a human approval
  when the workflow requires one.
- A continuous workflow pauses on its own while **3 runs wait for approval** (`CONTINUOUS_MAX_WAITING` in
  `aentazo/platform/scheduler.py`), so an unattended room never buries the reviewer. Approve or reject and it
  continues.
- **Stop all runs** on the room cancels every queued run and stops running ones at the next safe point.

API: `POST /api/v1/teams/{room}/autopilot {enabled, mode: continuous|schedule, every_minutes, workflows?}`,
`POST /api/v1/teams/{room}/stop`. A single workflow can also be set to `continuous` in its trigger editor
(`PATCH /pipelines/{id}` with `trigger: {type: "continuous", every_minutes}`).

## Why a second run is never empty (SEO room)

The Topic Idea Finder keeps a **backlog** in the *Blog topic ideas* dataset:

1. Every idea it ever suggested is stored with a status: `queued`, `written` or `dropped`.
2. On each run, ideas that have since been written are marked `written`. Queued ideas go to the writer first.
3. The model is told every topic that already exists or is queued, so it proposes **new** subjects.
4. Each run reads a different slice of the site's pages, so new subjects surface.
5. If a topic has no news from the last 30 days, the source search looks back one year before the topic is skipped
   (`widen_search` on the Topic / Blog Finder).

To stop a topic forever, set its status to `dropped` in the dataset.

## Fleet (live)

`/fleet` (API `GET /api/v1/ops/fleet`) shows:

- Every queued, working and waiting run across all rooms, with its current step, progress, and a Stop button.
- Capacity: run lanes (`MODEL_CONCURRENCY`), parallel calls per agent (`AGENT_PARALLELISM`), model requests in
  flight (`MODEL_MAX_INFLIGHT`), page fetches at once.
- The model server: which models are loaded in memory right now (Ollama `/api/ps`), model calls and tokens in the
  last hour, tokens per second.
- Advice when runs queue because only one lane exists, or when no worker is alive.

## What changed on your website

Every room that writes or publishes has a **What changed on your website** card
(`GET /api/v1/teams/{room}/changes`). Each article shows where it is and, when it is not live, why:

| State | Meaning |
| --- | --- |
| Live · verified | Published and the live page matches what was approved |
| Live | Published (no live check yet) |
| Live · differs | Published but the live page differs (the mismatches are listed) |
| Needs your approval | The run is paused before publishing |
| Held by quality gate | The quality gate's failed checks are listed |
| Approved / Post manually | Waiting for a publishing connection, or for a person to post it |
| Failed / Rejected | The delivery error or the reviewer's reason |

Code patches (pull requests), search-engine pings (IndexNow) and other external effects come from the audit log
of side-effect tools, with their link and result.

## Agent tuning

Every agent that uses a model has a **Tuning** section (room › agent › Customise):

| Setting | Effect |
| --- | --- |
| House rules | Added to the instructions of every model step of that agent; evidence and safety rules still win |
| Model for writing / quick steps | Any model installed on the model server, per agent |
| Creativity | Per step (default), precise 0.1, balanced 0.4, creative 0.8 |
| Model calls at the same time | How many article sections or items the agent writes at once |

All tuning is part of the agent's versioned config: every save is a version you can restore.

## Room settings (simple customisation)

Each room's page has a **Room settings** card with a handful of plain settings (`quick_settings` in
`config/teams/<room>.yaml`). One setting can set several agents at once. For example, *Longest article* sets both
the Blog Writer and the Quality & Fact Gate. Saving gives every changed agent one new version, noted
"Quick settings", that you can restore. Everything else stays on each agent's Customise page (**Advanced**).

API: `GET /api/v1/teams/{room}/settings`, `PUT /api/v1/teams/{room}/settings {values: {key: value}}`. The registry
refuses a quick setting whose target is not a real agent setting, or whose targets have different types.

## Rooms that work together

When a room is activated, any **empty** dataset setting in another room that points at one of its datasets is
filled in, and the agent gets a new version noted "Linked to …". For example, activating the Web Scraper Room
after the SEO Room connects *Competitor topics* to the Topic / Blog Finder. New competitor posts then become
topic ideas, but only when they are about something your site covers. A value you chose yourself is never
overwritten.
