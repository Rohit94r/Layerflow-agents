# Connecting client websites

Pick the path that matches the client's site. Every path uses the same building blocks:

| Building block | What it is | Where |
| --- | --- | --- |
| **API key** | `lf_pk_…`, bound to one workspace, with scopes `content:read` · `datasets:read` · `assistant:chat` · `runs:write` · `runs:read` | Dashboard → Developers |
| **Public API** | Read published content and datasets, ask the assistant, start agents and workflows | `/api/public/v1/…` ([API.md §6](../platform/API.md#6-public-api-apipublicv1)) |
| **Connection** | Where the Publisher & Verifier delivers (Next.js, WordPress, webhook, Ghost, Telegram, Slack, Discord, email, CRM / REST API, GitHub for code patches) | Dashboard → Connections |
| **Signed webhook** | `content.published` POST with an `X-Aentazo-Signature` HMAC | [webhook.md](./webhook.md) |
| **Widget** | One `<script>` tag that adds the comparison assistant to any page | [embed-widget.md](./embed-widget.md) |

## Which guide?

| Client site | Guide | Effort |
| --- | --- | --- |
| Next.js (App Router) | [nextjs.md](./nextjs.md) | 2 files + 3 env vars, about 10 minutes |
| WordPress | [wordpress.md](./wordpress.md) | Application Password (no plugin), or upload one plugin file |
| Plain HTML / Webflow / Wix / Shopify | [embed-widget.md](./embed-widget.md) | Paste one script tag |
| Custom backend (Node, Python, PHP…) | [webhook.md](./webhook.md) + the Public API | Verify one HMAC header |
| Any app that should **start** agents or workflows and read the results (forms → Lead Desk, cron → SEO team) | [sdk.md](./sdk.md): TypeScript and Python SDKs, REST, optional MCP | A few lines |
| Telegram · Slack · Discord · email · Ghost · CRM / REST API | [channels.md](./channels.md) | 2–5 minutes each |

Ready-to-copy code lives in [`/integrations`](../../integrations/):

```
integrations/
  nextjs/            lib/aentazo.ts · app/api/aentazo/route.ts
  wordpress/         aentazo-connector/aentazo-connector.php (plugin)
  webhook-receivers/ express.js · fastapi_receiver.py
  mcp/               aentazo_mcp.py (optional MCP adapter)
packages/sdk-typescript (@aentazo/sdk) · packages/sdk-python (aentazo_sdk)   API clients
apps/web/public/widget.js   the embeddable assistant (served at https://<your-aentazo-domain>/widget.js)
```
