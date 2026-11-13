"use client";

import { useQuery } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { useState } from "react";
import { Badge, Banner, Button, Card, CardHeader, ErrorState, Field, Input, Skeleton } from "@/components/ui";
import { del, get, post } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";

type ApiKey = {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  active: boolean;
  created_at: string;
  last_used_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
};

const SCOPES = [
  { value: "api.read", label: "Read API", hint: "List workflows, runs and packs" },
  { value: "workflow.run", label: "Start workflows", hint: "Create workflow runs" },
  { value: "workflow.approve", label: "Approve workflows", hint: "Decide pending approvals" },
] as const;

export function ApiKeysSettings({ isOwner }: { isOwner: boolean }) {
  const query = useQuery({ queryKey: ["api-keys"], queryFn: () => get<{ items: ApiKey[] }>("/settings/api-keys") });
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState<string[]>(["api.read", "workflow.run"]);
  const [expiresInDays, setExpiresInDays] = useState("");
  const [token, setToken] = useState<string | null>(null);

  const create = useAction(() => post<{ item: ApiKey; token: string }>("/settings/api-keys", {
    name,
    scopes,
    expires_in_days: expiresInDays ? Number(expiresInDays) : null,
  }), {
    success: "API key created",
    invalidate: [["api-keys"]],
    onSuccess: (result) => { setToken(result.token); setName(""); },
  });
  const rotate = useAction((id: string) => post<{ item: ApiKey; token: string }>(`/settings/api-keys/${id}/rotate`), {
    success: "API key rotated; the previous token is revoked",
    invalidate: [["api-keys"]],
    onSuccess: (result) => setToken(result.token),
  });
  const revoke = useAction((id: string) => del(`/settings/api-keys/${id}`), {
    success: "API key revoked",
    invalidate: [["api-keys"]],
  });

  return (
    <div className="space-y-4">
      <Banner tone="info" title="Server-to-server access">
        API keys authenticate requests with an <code>Authorization: Bearer</code> header. Tokens are shown once; store them in your backend secret manager. Keys are tenant-scoped and cannot cross workspaces.
      </Banner>
      <Card>
        <CardHeader title="Create API key" subtitle="Choose only the scopes the integration needs. Expiry is optional but recommended." />
        <div className="grid gap-3 p-4 md:grid-cols-3">
          <Field label="Key name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Production automation" /></Field>
          <Field label="Expires in days (optional)"><Input type="number" min={1} max={3650} value={expiresInDays} onChange={(e) => setExpiresInDays(e.target.value)} placeholder="Never" /></Field>
          <Field label="Scopes">
            <div className="space-y-1 pt-1 text-xs text-ink-2">
              {SCOPES.map((scope) => (
                <label key={scope.value} className="flex items-start gap-2" title={scope.hint}>
                  <input
                    type="checkbox"
                    className="mt-0.5 accent-accent"
                    checked={scopes.includes(scope.value)}
                    onChange={(e) => setScopes(e.target.checked ? [...scopes, scope.value] : scopes.filter((item) => item !== scope.value))}
                  />
                  {scope.label}
                </label>
              ))}
            </div>
          </Field>
        </div>
        <div className="border-t border-line px-4 py-3">
          <Button variant="primary" icon={<KeyRound className="size-3.5" />} loading={create.isPending} onClick={() => create.mutate(undefined)} disabledReason={!isOwner ? "Only owners can create API keys" : name.trim().length < 2 ? "Enter a key name" : !scopes.length ? "Select at least one scope" : null}>
            Create API key
          </Button>
        </div>
        {token ? (
          <div className="mx-4 mb-4 rounded border border-warn/40 bg-warn-soft p-3">
            <p className="text-sm font-semibold">Copy this token now — it will not be shown again</p>
            <code className="mt-2 block break-all text-xs">{token}</code>
            <p className="mt-2 text-xs text-ink-2">Send it as <code>Authorization: Bearer &lt;token&gt;</code> to <code>/api/v1</code>. The API also supports the MCP JSON-RPC endpoint at <code>/api/v1/mcp</code>.</p>
            <Button size="xs" className="mt-2" onClick={() => { void navigator.clipboard.writeText(token); }}>Copy token</Button>
            <Button size="xs" variant="ghost" className="mt-2" onClick={() => setToken(null)}>Dismiss</Button>
          </div>
        ) : null}
      </Card>
      <Card>
        <CardHeader title="Workspace API keys" />
        {query.isPending ? <Skeleton className="m-4 h-24" /> : query.isError ? <ErrorState error={query.error} onRetry={() => query.refetch()} /> : (
          <div className="divide-y divide-line">
            {query.data.items.map((key) => (
              <div key={key.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <div className="min-w-48 flex-1">
                  <p className="text-sm font-medium text-ink">{key.name} <span className="font-mono text-xs text-muted">{key.prefix}…</span></p>
                  <p className="text-xs text-muted">
                    {key.scopes.join(", ")} · created {dateTime(key.created_at)} · {key.last_used_at ? `last used ${dateTime(key.last_used_at)}` : "never used"}
                    {key.expires_at ? ` · expires ${dateTime(key.expires_at)}` : ""}
                  </p>
                </div>
                <Badge tone={key.active ? "ok" : "neutral"}>{key.active ? "active" : key.revoked_at ? "revoked" : "inactive"}</Badge>
                {key.active ? <>
                  <Button size="xs" loading={rotate.isPending} disabledReason={!isOwner ? "Only owners can rotate keys" : null} onClick={() => rotate.mutate(key.id)}>Rotate</Button>
                  <Button size="xs" variant="danger" loading={revoke.isPending} disabledReason={!isOwner ? "Only owners can revoke keys" : null} onClick={() => revoke.mutate(key.id)}>Revoke</Button>
                </> : null}
              </div>
            ))}
            {!query.data.items.length ? <p className="p-4 text-sm text-muted">No API keys yet.</p> : null}
          </div>
        )}
      </Card>
    </div>
  );
}
