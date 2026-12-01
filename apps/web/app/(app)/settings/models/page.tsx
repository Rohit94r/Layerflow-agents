"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { usePermissions } from "@/components/platform/kit";
import { Banner, Button, Card, CardHeader, ErrorState, Field, Input, PageHeader, Skeleton, StatusDot } from "@/components/ui";
import { get, post } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import type { ModelsUpdate, ModelsView } from "@/lib/types";

/** Agents ask for a role (fast / writer), never a model name. This page shows the instance defaults and lets the
 * workspace pick another model per role (an Ollama tag the endpoint has). Empty = use the instance default. */
export default function ModelsSettingsPage() {
  const perms = usePermissions();
  const q = useQuery({ queryKey: ["models"], queryFn: () => get<ModelsView>("/settings/models") });
  const [fast, setFast] = useState("");
  const [writer, setWriter] = useState("");
  useEffect(() => {
    if (q.data) {
      setFast(q.data.workspace.fast ?? "");
      setWriter(q.data.workspace.writer ?? "");
    }
  }, [q.data]);
  const save = useAction((body: ModelsUpdate) => post<ModelsView>("/settings/models", body), {
    success: "Model roles saved",
    invalidate: [["models"], ["health"]],
  });

  const m = q.data;
  const dirty = m ? (m.workspace.fast ?? "") !== fast.trim() || (m.workspace.writer ?? "") !== writer.trim() : false;
  const listId = "available-models";

  return (
    <div className="mx-auto max-w-[880px]">
      <PageHeader title="Models" subtitle="Which local model each agent role uses in this workspace." />
      {q.isPending ? <Skeleton className="h-80 rounded-xl" /> : null}
      {q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : null}
      {m ? (
        <div className="space-y-5">
          {!m.reachable ? (
            <Banner tone="warn" title="The model endpoint is not reachable">
              {m.detail ?? "Start Ollama (or check OLLAMA_BASE_URL) so agents can write and extract."}
            </Banner>
          ) : null}
          <Card>
            <CardHeader title="Provider" subtitle="Set on the server (.env): MODEL_PROVIDER, OLLAMA_BASE_URL." />
            <dl className="grid grid-cols-[150px_1fr] gap-y-2 px-5 py-4 text-[13px]">
              <dt className="text-muted">Provider</dt>
              <dd className="flex items-center gap-1.5 text-ink">
                <StatusDot status={m.reachable ? "ok" : "down"} /> {m.provider} · {m.reachable ? "reachable" : "unreachable"}
              </dd>
              <dt className="text-muted">Endpoint</dt>
              <dd className="font-mono text-xs break-all text-ink-2">{m.base_url ?? "—"}</dd>
              <dt className="text-muted">Instance defaults</dt>
              <dd className="text-ink-2">
                fast <span className="font-mono text-ink">{m.defaults.fast}</span> · writer <span className="font-mono text-ink">{m.defaults.writer}</span> · embed{" "}
                <span className="font-mono text-ink">{m.defaults.embed}</span>
                {m.defaults.vision ? (
                  <>
                    {" "}
                    · vision <span className="font-mono text-ink">{m.defaults.vision}</span>
                  </>
                ) : null}
              </dd>
              <dt className="text-muted">Limits</dt>
              <dd className="text-ink-2">
                context {m.defaults.num_ctx} tokens · timeout {m.defaults.timeout_s}s · {m.defaults.concurrency} model job(s) at a time
              </dd>
              <dt className="text-muted">Installed models</dt>
              <dd className="text-ink-2">{m.available.length ? m.available.join(", ") : "none reported"}</dd>
            </dl>
          </Card>

          <Card>
            <CardHeader title="This workspace" subtitle="Leave a role empty to use the instance default. A writer failure falls back to the fast model and flags the output for review." />
            <form
              className="space-y-4 px-5 py-4"
              onSubmit={(e) => {
                e.preventDefault();
                save.mutate({ fast: fast.trim() || null, writer: writer.trim() || null });
              }}
            >
              <datalist id={listId}>
                {m.available.map((name) => (
                  <option key={name} value={name} />
                ))}
              </datalist>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Fast role" hint={`In effect: ${m.effective.fast}`}>
                  <Input list={listId} value={fast} onChange={(e) => setFast(e.target.value)} placeholder={m.defaults.fast} className="font-mono text-[12.5px]" />
                </Field>
                <Field label="Writer role" hint={`In effect: ${m.effective.writer}`}>
                  <Input list={listId} value={writer} onChange={(e) => setWriter(e.target.value)} placeholder={m.defaults.writer} className="font-mono text-[12.5px]" />
                </Field>
              </div>
              <div className="flex justify-end">
                <Button type="submit" variant="primary" loading={save.isPending} disabledReason={perms.reason("workspace.manage") ?? (dirty ? null : "No changes to save")}>
                  Save
                </Button>
              </div>
            </form>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
