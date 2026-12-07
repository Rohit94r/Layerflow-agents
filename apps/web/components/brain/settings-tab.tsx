"use client";

// How the brain learns: whether notes and skills written by agents need a human first, and whether the learning
// loop records lessons after runs and human decisions.
import { usePermissions } from "@/components/platform/kit";
import { Card, CardHeader, ErrorState, SkeletonRows, Toggle } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useBrainSettings, useUpdateBrainSettings } from "@/lib/brain-api";
import type { BrainSettings } from "@/lib/brain-types";
import { useToast } from "@/lib/toast";

const ROWS: { key: keyof BrainSettings; label: string; hint: string }[] = [
  {
    key: "memory_write_approval",
    label: "Approve memory written by agents",
    hint: "Notes an agent or the learning loop wants to remember wait for your approval before any agent reads them. Notes you add yourself are always saved directly.",
  },
  {
    key: "skill_write_approval",
    label: "Approve skills written by agents",
    hint: "New or improved skills proposed by an agent wait for your approval before they are used.",
  },
  {
    key: "learning_enabled",
    label: "Learn from runs and decisions",
    hint: "After a run finishes, fails or is rejected with a reason, the agents record a short lesson so the next run avoids the same problem.",
  },
];

export function SettingsTab() {
  const settings = useBrainSettings();
  const update = useUpdateBrainSettings();
  const perms = usePermissions();
  const reason = perms.reason("agents.manage");
  const toast = useToast();

  if (settings.isPending) return <SkeletonRows rows={3} />;
  if (settings.isError) return <ErrorState error={settings.error} onRetry={() => settings.refetch()} />;
  const s = settings.data;
  return (
    <Card className="max-w-3xl">
      <CardHeader title="Learning and approvals" subtitle={reason ?? "Changes apply to this workspace immediately."} />
      <ul className="divide-y divide-line">
        {ROWS.map((r) => (
          <li key={r.key} className="flex items-start justify-between gap-4 px-5 py-4">
            <div className="min-w-0">
              <p className="text-[13.5px] font-medium text-ink">{r.label}</p>
              <p className="mt-0.5 text-[12.5px] text-ink-2">{r.hint}</p>
            </div>
            <Toggle
              checked={Boolean(s[r.key])}
              label={r.label}
              disabled={Boolean(reason) || update.isPending}
              onChange={(v) =>
                update.mutate({ [r.key]: v } as Partial<BrainSettings>, {
                  onSuccess: () => toast.success("Saved"),
                  onError: (e) => toast.error("Could not save", errorMessage(e)),
                })
              }
            />
          </li>
        ))}
      </ul>
    </Card>
  );
}
