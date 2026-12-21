# Lead Generation connections

Create these under Connections in the dashboard. Every connection belongs to one workspace; secrets are encrypted and never
shown again. Each has a Test button that makes a harmless read-only call (it never creates a campaign, document or message).
Only the provider's own hosts are contacted (the SSRF guard and a per-kind host allowlist apply), and TLS verification is always on.

| Connection | Used for | Fields | Test does |
| --- | --- | --- | --- |
| Instantly (`instantly`) | cold e-mail campaigns (`campaign.create`) | API key (secret), base URL (`https://api.instantly.ai`) | lists campaigns (limit 1) |
| PandaDoc (`pandadoc`) | proposals from a template (`proposal.create`) | API key (secret), base URL (`https://api.pandadoc.com`) | lists templates (count 1) |
| SerpApi (`serpapi`) | lead search, Google Maps engine (`places.search`) | API key (secret) | reads the account (no search credit) |
| Google Places (`google_places`) | lead search, Places API (New) Text Search | API key (secret) | one ID-only search |
| Apify (`apify`) | lead search with a Google Maps actor | API token (secret), actor (`compass~crawler-google-places`) | checks the token |
| E-mail (`email_smtp`, existing) | one-to-one outreach (`email.send`) | host, port, user, password, from | signs in, sends nothing |

## Setup

- **Instantly**: Settings, Integrations, API Keys; create a key with campaign and lead access (API v2, Bearer key).
- **PandaDoc**: Developer Dashboard, create a production API key (header `Authorization: API-Key <key>`). The template needs a
  recipient role named like the one the agent uses (default `Client`) and tokens that match the names the agent fills.
- **SerpApi**: copy the key from the dashboard. One search credit per query.
- **Google Places**: enable "Places API (New)" on a Cloud project with billing, create a key restricted to that API. Requests send
  `X-Goog-Api-Key` and a field mask (only the fields the room needs).
- **Apify**: copy the API token. The actor runs through `run-sync-get-dataset-items` (so a search must finish within about three minutes).
- **Gmail** works as an `email_smtp` connection: host `smtp.gmail.com`, port 587, STARTTLS, your address as user and an app password.

## Tools and approval gates

| Tool | Effect | Gate |
| --- | --- | --- |
| `email.verify` | syntax, free-webmail / role / disposable flags, DNS MX (no SMTP probing: unreliable and abusive) | none (read-only) |
| `places.search` | reads businesses from the Maps provider | none (read-only) |
| `brain.search` | reads this workspace's memories | none (read-only) |
| `email.send` | sends one e-mail | sub-agent gates with effect `outreach` |
| `campaign.create` | creates an Instantly campaign and adds leads; paused unless `activate` | `outreach` |
| `proposal.create` | creates a PandaDoc draft; `send` only after PandaDoc has finished creating it | `outreach` |

A test run (no persistence) never calls any side-effect tool. The Instantly request shapes follow the public v2 reference and could
not be checked against a live account in the offline suite; run the Test and one small paused campaign first.
