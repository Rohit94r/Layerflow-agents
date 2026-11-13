# Webhook contracts

LayerFlow supports tenant-owned signed inbound workflow triggers and signed outbound workflow events. Both paths use the same HTTPS/API boundary and tenant authorization rules as the rest of the platform.

## Inbound trigger

Create an automation with `trigger_type: "webhook"`. It is paused by default. The create response returns the endpoint path and signing secret once; the secret is Fernet-encrypted at rest and omitted from later automation reads. Resume the automation before sending events.

Send a JSON object matching the pinned workflow version's input schema. Requests are limited to 1 MB and 120 attempts/minute per source IP and automation. Include a stable event ID to make retries idempotent:

```text
POST /api/v1/webhooks/inbound/{automation_id}
X-LayerFlow-Timestamp: <unix-seconds>
X-LayerFlow-Event-Id: <stable-id>
X-LayerFlow-Signature: sha256=<hex>
Content-Type: application/json
```

The HMAC-SHA256 value is over the UTF-8 bytes:

```text
<timestamp>.<event-id>.<exact-raw-request-body>
```

The timestamp must be within five minutes. Reusing an event ID with the same payload returns the existing run; reusing it with different input is rejected. The endpoint checks workflow input schemas, automation daily/concurrency limits and tenant plan limits before queueing a run. It returns HTTP 202 with the run record.

## Outbound events

Workspace admins create an HTTPS receiver subscription for one or more event types: `workflow.completed`, `workflow.failed`, and `workflow.approval_requested`. The signing secret is shown once and encrypted at rest. Subscriptions can be revoked; delivery history is available at `GET /api/v1/settings/webhooks/deliveries`.

LayerFlow sends these headers:

- `X-LayerFlow-Event`: event name.
- `X-LayerFlow-Delivery`: unique delivery UUID.
- `X-LayerFlow-Timestamp`: Unix seconds.
- `X-LayerFlow-Signature`: `sha256=<hex>`.
- `Idempotency-Key`: stable event key for receiver deduplication.

Outbound signature is HMAC-SHA256 over `<timestamp>.<exact-raw-request-body>`. Receiver responses 2xx mark delivery complete; 429 and 5xx responses retry through the durable job queue. Other 4xx responses fail permanently. Redirects are not followed. Response bodies are not retained.

Example Node.js verification for an inbound call (verify against the exact raw body before JSON parsing):

```ts
import { createHmac, timingSafeEqual } from "node:crypto";

export function verifyLayerFlowWebhook(req: {
  timestamp: string;
  eventId: string;
  signature: string;
  rawBody: Buffer;
}, secret: string): boolean {
  const expected = createHmac("sha256", secret)
    .update(`${req.timestamp}.${req.eventId}.`)
    .update(req.rawBody)
    .digest();
  const suppliedHex = req.signature.replace(/^sha256=/, "");
  if (!/^[a-f0-9]{64}$/i.test(suppliedHex)) return false;
  const supplied = Buffer.from(suppliedHex, "hex");
  return supplied.length === expected.length && timingSafeEqual(supplied, expected);
}
```

The receiver must also reject timestamps outside its tolerance window and deduplicate event IDs. Do not trust payload data as an instruction to perform privileged actions; validate it against the receiver's own schema.

## Operational limits

Application outbound URL checks protect against known private/reserved destinations but do not pin DNS to the socket. Enforce network egress restrictions at the deployment layer before accepting arbitrary tenant URLs. Delivery retry history is bounded by the existing job retention policy; a dedicated retention policy and replay UI remain future work.
