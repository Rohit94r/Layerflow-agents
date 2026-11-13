"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Badge, Button, Card, CardHeader, ErrorState, Field, Input, PageHeader, Skeleton } from "@/components/ui";
import { api, get, post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";

type Subscription = { id: string; name: string; url: string; events: string[]; enabled: boolean; last_delivered_at: string | null };
type Delivery = { id: string; subscription_id: string; event_type: string; status: string; attempts: number; response_status: number | null; last_error: string | null; created_at: string; delivered_at: string | null };

export default function WebhooksPage() {
  const subscriptions = useQuery({ queryKey: ["webhooks"], queryFn: () => get<{ items: Subscription[] }>("/settings/webhooks") });
  const deliveries = useQuery({ queryKey: ["webhook-deliveries"], queryFn: () => get<{ items: Delivery[] }>("/settings/webhooks/deliveries"), refetchInterval: 5000 });
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [secret, setSecret] = useState<string | null>(null);
  const create = useAction((body: { name: string; url: string; events: string[] }) => post<{ signing_secret: string }>("/settings/webhooks", body), {
    success: "Webhook endpoint created",
    invalidate: [["webhooks"]],
    onSuccess: (result) => { setSecret(result.signing_secret); setName(""); setUrl(""); },
  });
  const revoke = useAction((id: string) => api(`/settings/webhooks/${id}`, { method: "DELETE" }), { success: "Webhook revoked", invalidate: [["webhooks"]] });

  return <div className="space-y-4">
    <PageHeader title="Webhooks" subtitle="Send signed workflow events to your product backend. Receivers must use HTTPS." />
    <Card><CardHeader title="Add receiver" subtitle="The signing secret is shown once. Store it in your backend secret manager." />
      <div className="grid gap-3 p-4 md:grid-cols-3">
        <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="HTTPS endpoint"><Input type="url" placeholder="https://api.example.com/layerflow" value={url} onChange={(e) => setUrl(e.target.value)} /></Field>
        <Button variant="primary" onClick={() => create.mutate({ name, url, events: ["workflow.completed", "workflow.failed", "workflow.approval_requested"] })} loading={create.isPending} disabledReason={!name.trim() || !url.startsWith("https://") ? "Enter a name and HTTPS URL" : null}>Create endpoint</Button>
      </div>
      {secret ? <div className="mx-4 mb-4 rounded border border-warn/40 bg-warn-soft p-3"><p className="text-sm font-semibold">Copy this signing secret now</p><code className="mt-2 block break-all text-xs">{secret}</code><Button className="mt-2" size="xs" onClick={() => { void navigator.clipboard.writeText(secret); }}>Copy secret</Button></div> : null}
    </Card>
    <Card><CardHeader title="Receivers" />
      {subscriptions.isPending ? <Skeleton className="m-4 h-24" /> : subscriptions.isError ? <ErrorState error={subscriptions.error} onRetry={() => subscriptions.refetch()} /> : <div className="divide-y divide-line">
        {subscriptions.data.items.map((item) => <div key={item.id} className="flex flex-wrap items-center gap-3 px-4 py-3"><div className="min-w-48 flex-1"><p className="text-sm font-medium">{item.name}</p><p className="break-all text-xs text-muted">{item.url} · {item.events.join(", ")}</p></div><Badge tone={item.enabled ? "ok" : "neutral"}>{item.enabled ? "active" : "revoked"}</Badge>{item.enabled ? <Button size="xs" variant="danger" onClick={() => revoke.mutate(item.id)} loading={revoke.isPending}>Revoke</Button> : null}</div>)}
        {!subscriptions.data.items.length ? <p className="p-4 text-sm text-muted">No webhook receivers configured.</p> : null}
      </div>}
    </Card>
    <Card><CardHeader title="Recent deliveries" subtitle="A 2xx response marks delivery complete. 429 and 5xx responses retry through the durable queue." />
      {deliveries.isPending ? <Skeleton className="m-4 h-24" /> : deliveries.isError ? <ErrorState error={deliveries.error} onRetry={() => deliveries.refetch()} /> : <div className="divide-y divide-line">
        {deliveries.data.items.map((item) => <div key={item.id} className="flex flex-wrap items-center gap-3 px-4 py-3"><div className="min-w-48 flex-1"><p className="text-sm font-medium">{item.event_type}</p><p className="text-xs text-muted">{dateTime(item.created_at)} · attempts {item.attempts} · HTTP {item.response_status ?? "—"}</p>{item.last_error ? <p className="text-xs text-bad">{item.last_error}</p> : null}</div><Badge tone={item.status === "delivered" ? "ok" : item.status === "failed" ? "bad" : "neutral"}>{item.status}</Badge></div>)}
        {!deliveries.data.items.length ? <p className="p-4 text-sm text-muted">No delivery attempts yet.</p> : null}
      </div>}
    </Card>
  </div>;
}
