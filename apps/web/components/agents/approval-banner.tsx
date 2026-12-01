"use client";

// One-tap approve / reject for a run paused before an external effect (publish, CRM push, notification, code PR).
import { Check, ExternalLink, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { usePermissions } from "@/components/platform/kit";
import { Banner, Button, Dialog, Field, Textarea } from "@/components/ui";
import { post } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import type { PipelineRun } from "@/lib/platform-types";

export function ApprovalBanner({ runId, runName, detail }: { runId: string; runName?: string | null; detail?: string | null }) {
  const perms = usePermissions();
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const invalidate = [["teams"], ["registry"], ["runs"], ["room-runs"]];
  const approve = useAction(() => post<PipelineRun>(`/runs/${runId}/approve`, {}), {
    success: "Approved — the team continues",
    invalidate,
  });
  const reject = useAction(() => post<PipelineRun>(`/runs/${runId}/reject`, { reason: reason || undefined }), {
    success: "Rejected — nothing was sent",
    invalidate,
    onSuccess: () => setRejecting(false),
  });
  const why = perms.reason("content.approve");
  return (
    <>
      <Banner
        tone="warn"
        title={`${runName ?? "This run"} is waiting for your approval`}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Link href={`/runs/${runId}`} className="inline-flex h-8 items-center gap-1 rounded-lg px-2 text-[12.5px] font-medium hover:underline">
              Review details <ExternalLink className="size-3.5" aria-hidden />
            </Link>
            <Button size="sm" variant="secondary" icon={<X className="size-3.5" />} disabledReason={why} onClick={() => setRejecting(true)}>
              Reject
            </Button>
            <Button size="sm" variant="primary" icon={<Check className="size-3.5" />} loading={approve.isPending} disabledReason={why} onClick={() => approve.mutate(undefined)}>
              Approve
            </Button>
          </div>
        }
      >
        {detail ?? "Nothing leaves Aentazo until you approve. Review the drafts and the step details, then approve or reject."}
      </Banner>
      <Dialog
        open={rejecting}
        onClose={() => setRejecting(false)}
        title="Reject this run"
        description="Nothing is published or sent. The reason is stored with the run and its drafts."
        footer={
          <>
            <Button variant="ghost" onClick={() => setRejecting(false)}>
              Cancel
            </Button>
            <Button variant="danger" loading={reject.isPending} onClick={() => reject.mutate(undefined)}>
              Reject run
            </Button>
          </>
        }
      >
        <Field label="Reason (shown in the run history)">
          <Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. The fees figure for Pune is out of date" />
        </Field>
      </Dialog>
    </>
  );
}
