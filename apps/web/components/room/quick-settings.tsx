"use client";

// The room's few plain settings in one small form (simple customisation). One value can set several agents at once
// (e.g. "Longest article" sets the writer and the quality gate); every save is a restorable version on each agent.
// Everything else stays on each agent's Customise page.

import { Settings2, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ConfigForm } from "@/components/platform/config-form";
import { usePermissions } from "@/components/platform/kit";
import { Button, Card, CardHeader } from "@/components/ui";
import { useQuickSettings, useSaveQuickSettings } from "@/lib/aentazo-api";
import { errorMessage } from "@/lib/api";
import { useToast } from "@/lib/toast";

export function QuickSettings({ teamKey, firstAgent }: { teamKey: string; firstAgent?: string }) {
  const q = useQuickSettings(teamKey);
  const save = useSaveQuickSettings(teamKey);
  const perms = usePermissions();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const fields = useMemo(() => q.data?.fields ?? [], [q.data]);
  const initial = useMemo(() => Object.fromEntries(fields.map((f) => [f.key, f.value])), [fields]);
  useEffect(() => setValues(initial), [initial]);
  if (!fields.length) return null;
  const changed = Object.fromEntries(Object.entries(values).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(initial[k])));
  const dirty = Object.keys(changed).length > 0;
  const reason = perms.reason("agents.manage") ?? (q.data?.activated === false ? "Activate the room first" : !dirty ? "No changes" : null);
  // The first few settings are always visible; the rest open with "More settings".
  const shown = open ? fields : fields.slice(0, 4);
  return (
    <Card>
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <SlidersHorizontal className="size-4 text-muted" aria-hidden /> Room settings
          </span>
        }
        subtitle="The few things you usually change. Each one is applied to every agent that needs it."
        actions={
          firstAgent ? (
            <Link href={`/teams/${teamKey}/${firstAgent}`} className="inline-flex items-center gap-1 text-[12.5px] text-muted hover:text-ink">
              <Settings2 className="size-3.5" aria-hidden /> Advanced
            </Link>
          ) : null
        }
      />
      <div className="p-4">
        <ConfigForm schema={shown} value={values} onChange={setValues} disabled={Boolean(perms.reason("agents.manage"))} compact />
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          {fields.length > 4 ? (
            <button type="button" className="text-[12.5px] font-medium text-ink-2 hover:text-ink" onClick={() => setOpen(!open)}>
              {open ? "Fewer settings" : `More settings (${fields.length - 4})`}
            </button>
          ) : (
            <span />
          )}
          <div className="flex items-center gap-2">
            {dirty ? (
              <Button size="sm" variant="ghost" onClick={() => setValues(initial)}>
                Undo
              </Button>
            ) : null}
            <Button
              size="sm"
              variant="primary"
              loading={save.isPending}
              disabledReason={reason}
              onClick={() =>
                save.mutate(changed, {
                  onSuccess: (r) =>
                    toast.success("Settings saved", r.changed?.length ? `Updated: ${r.changed.join(", ")} (each as a new version you can restore).` : "Nothing needed to change."),
                  onError: (e) => toast.error("Could not save", errorMessage(e)),
                })
              }
            >
              Save settings
            </Button>
          </div>
        </div>
      </div>
    </Card>
  );
}
