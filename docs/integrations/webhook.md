# Webhooks (any backend)

When the Auto Publisher sends content to a **Webhook** or **Next.js** connection, Aentazo POSTs:

```http
POST <your URL>
Content-Type: application/json
X-Aentazo-Event: content.published
X-Aentazo-Signature: sha256=<hex HMAC-SHA256 of the raw request body, keyed with the connection secret>
X-LayerFlow-Event / X-LayerFlow-Signature: the same values under the previous names (older receivers keep working)
```

```json
{
  "event": "content.published",
  "workspace": "collegeapplier",
  "content": {
    "id": "…", "slug": "rbi-holds-repo-rate-at-6-5", "title": "…", "summary": "…",
    "body_markdown": "…", "body_html": "…", "format": "article",
    "variants": { "linkedin_post": "…", "x_thread": "…", "instagram_caption": "…" },
    "tags": ["markets", "rbi"], "image_url": null, "source_url": "https://…",
    "seo": { "title_tag": "…", "meta_description": "…", "json_ld": { } },
    "published_at": "2026-11-13T08:30:00Z"
  }
}
```

**Verify the signature on the raw bytes** before parsing, and respond `2xx` within 10 seconds. Non-2xx responses are retried 3 times (30 s, 2 min, 10 min), and the failure is shown on the content item in the dashboard.

Ready-made receivers: [`integrations/webhook-receivers/express.js`](../../integrations/webhook-receivers/express.js), [`fastapi_receiver.py`](../../integrations/webhook-receivers/fastapi_receiver.py), the Next.js route in [`integrations/nextjs/app/api/layerflow/route.ts`](../../integrations/nextjs/app/api/layerflow/route.ts), and the WordPress plugin.

## Inbound: trigger a pipeline from outside

Each pipeline with a **webhook trigger** gets a URL like:

```
POST https://agents.yourcompany.com/api/public/v1/hooks/pipelines/<pipeline id>?token=<secret>
```

Call it from a form submission, a cron job, Zapier/Make, or another system to start a run. The token is shown on the pipeline page and can be rotated by switching the trigger off and on.

The JSON (or form) body becomes the run's input item: `{"items": [...]}` is used as is, any other object becomes one
item whose `data` is the body (the Lead Desk reads `name`, `email`, `phone`, `city`, `course`, `budget`,
`timeline_days`, `source` from it).

**Optional signature.** Send `X-Aentazo-Signature: sha256=<hex HMAC-SHA256 of the raw body, keyed with the webhook
token>`. When the header is present it must match, or the call is refused with `401 invalid_signature`.

**Idempotent by event id.** Send `Idempotency-Key: <your event id>` (or `X-Event-Id`, or an `event_id` field in the
body). A repeat within 24 hours returns the first run's id with `"duplicate": true` and starts nothing.

```bash
BODY='{"event_id":"form-123","name":"Asha","email":"asha@school.example.org","city":"pune","course":"mba","budget":250000}'
SIG="sha256=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$TOKEN" | cut -d' ' -f2)"
curl -X POST "$HOOK_URL" -H 'Content-Type: application/json' -H "X-Aentazo-Signature: $SIG" -d "$BODY"
```

Calls are rate-limited per pipeline (30 a minute).
