"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Circle, Rocket } from "lucide-react";
import Link from "next/link";
import { Badge, Banner, Button, Card, CardHeader, ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { get, post, put } from "@/lib/api";
import { useAction, useMe } from "@/lib/hooks";

type Step = { key: string; label: string; optional: boolean; complete: boolean };
type Onboarding = {
  items: Step[];
  completed_required: number;
  required_total: number;
  percent: number;
  dismissed: boolean;
  activated_at: string | null;
  activated: boolean;
};

const STEP_LINKS: Record<string, string> = {
  workspace_profile: "/settings?tab=general",
  brand: "/settings?tab=general",
  install_pack: "/workflows",
  first_workflow: "/workflows",
  first_run: "/runs",
  automation: "/automations",
  webhook: "/webhooks",
  api_key: "/settings?tab=api-keys",
};

export default function OnboardingPage() {
  const me = useMe();
  const query = useQuery({ queryKey: ["onboarding"], queryFn: () => get<Onboarding>("/settings/onboarding") });
  const isOwner = me.data?.user.role === "owner";
  const setStep = useAction((body: { completed: Record<string, boolean> }) => put<Onboarding>("/settings/onboarding", body), {
    success: "Onboarding progress updated",
    invalidate: [["onboarding"]],
  });
  const dismiss = useAction(() => put<Onboarding>("/settings/onboarding", { dismissed: true }), {
    success: "Onboarding checklist dismissed",
    invalidate: [["onboarding"]],
  });
  const activate = useAction(() => post<Onboarding>("/settings/onboarding/activate"), {
    success: "Workspace activated",
    invalidate: [["onboarding"]],
  });

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <PageHeader
        title="Workspace onboarding"
        subtitle="Finish the required steps, invite your team, then activate the workspace. Steps marked optional can be completed later."
        actions={query.data?.activated ? <Badge tone="ok">Activated</Badge> : null}
      />
      {query.isPending ? <Skeleton className="h-96" /> : query.isError ? <ErrorState error={query.error} onRetry={() => query.refetch()} /> : (() => {
        const data = query.data;
        return <>
          {data.activated ? <Banner tone="ok" title="Workspace activated">
            Onboarding is complete{data.activated_at ? ` since ${new Date(data.activated_at).toLocaleDateString()}` : ""}. You can revisit this checklist at any time.
          </Banner> : null}
          <Card>
            <CardHeader
              title="Setup progress"
              subtitle={`${data.completed_required} of ${data.required_total} required steps complete`}
              actions={<span className="font-display text-lg font-semibold text-ink tabular-nums">{data.percent}%</span>}
            />
            <div className="p-4">
              <div className="h-2 overflow-hidden rounded-full bg-surface-2" role="progressbar" aria-valuenow={data.percent} aria-valuemin={0} aria-valuemax={100} aria-label="Onboarding progress">
                <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${data.percent}%` }} />
              </div>
              <ul className="mt-4 divide-y divide-line">
                {data.items.map((item) => (
                  <li key={item.key} className="flex flex-wrap items-center gap-3 py-3">
                    <button
                      type="button"
                      role="checkbox"
                      aria-checked={item.complete}
                      aria-label={`Mark ${item.label} ${item.complete ? "incomplete" : "complete"}`}
                      disabled={!isOwner || setStep.isPending}
                      onClick={() => setStep.mutate({ completed: { [item.key]: !item.complete } })}
                      className="shrink-0 rounded text-muted transition-colors hover:text-accent disabled:cursor-not-allowed disabled:opacity-60"
                      title={isOwner ? "Toggle manual completion" : "Only owners can update onboarding progress"}
                    >
                      {item.complete ? <CheckCircle2 className="size-5 text-ok" aria-hidden /> : <Circle className="size-5" aria-hidden />}
                    </button>
                    <div className="min-w-0 flex-1">
                      <p className={`text-sm ${item.complete ? "text-muted line-through" : "font-medium text-ink"}`}>{item.label}</p>
                      {item.optional ? <p className="text-xs text-muted">Optional</p> : null}
                    </div>
                    <Link href={STEP_LINKS[item.key] ?? "/"} className="inline-flex items-center gap-1 rounded-md border border-line px-2 py-1 text-xs text-ink-2 hover:bg-surface-2">
                      Open <ArrowRight className="size-3" aria-hidden />
                    </Link>
                  </li>
                ))}
              </ul>
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <Button
                  variant="primary"
                  icon={<Rocket className="size-3.5" />}
                  loading={activate.isPending}
                  disabledReason={!isOwner ? "Only owners can activate the workspace" : data.percent < 100 ? "Complete all required steps first" : null}
                  onClick={() => activate.mutate(undefined)}
                >
                  Activate workspace
                </Button>
                <Button loading={dismiss.isPending} disabledReason={!isOwner ? "Only owners can dismiss onboarding" : null} onClick={() => dismiss.mutate(undefined)}>
                  {data.dismissed ? "Dismissed" : "Dismiss checklist"}
                </Button>
                <p className="text-xs text-muted">Owners can adjust progress manually when a step was completed outside LayerFlow.</p>
              </div>
            </div>
          </Card>
          <Card>
            <CardHeader title="What happens on activation" />
            <div className="space-y-2 p-4 text-sm text-ink-2">
              <p>The checklist is recorded in workspace settings and audited. Activation does not grant additional permissions or bypass approvals.</p>
              <p>Use <Link className="text-accent hover:underline" href="/settings?tab=api-keys">API keys</Link> for server-to-server workflow starts, and <Link className="text-accent hover:underline" href="/webhooks">webhooks</Link> to receive signed run events.</p>
            </div>
          </Card>
        </>;
      })()}
    </div>
  );
}
