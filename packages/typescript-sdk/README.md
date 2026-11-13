# `@layerflow/typescript-sdk`

Server-side TypeScript client for calling a LayerFlow workspace from a Next.js backend, route handler, server action, or trusted server process. Never put an API key in a client component or a `NEXT_PUBLIC_*` variable.

```ts
import { LayerFlowClient } from "@layerflow/typescript-sdk";

const layerflow = new LayerFlowClient({
  baseUrl: process.env.LAYERFLOW_API_URL!, // e.g. https://agents.example.com/api/v1
  apiKey: process.env.LAYERFLOW_API_KEY!, // scopes: api.read + workflow.run
});

const { items: workflows } = await layerflow.listWorkflows();
const started = await layerflow.startRun(workflows[0].id, { record: { institution_name: "Northbridge College" } }, crypto.randomUUID());
const detail = await layerflow.getRun(started.run.id);
```

The client currently lists packs/workflows/webhook subscriptions/deliveries, starts workflow runs, and reads run details. Create webhook subscriptions and make approval decisions through the authenticated workspace UI/API with an owner/admin session. The SDK package still needs a release/build pipeline before publication to a registry.

## Receiver verification

Use the raw request body and the signature rules in [`docs/architecture/WEBHOOKS.md`](../../docs/architecture/WEBHOOKS.md). Persist the inbound webhook secret in your server secret store, enforce timestamp tolerance, and deduplicate event IDs.
