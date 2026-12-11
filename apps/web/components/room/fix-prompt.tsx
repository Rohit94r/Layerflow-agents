"use client";

// "Fixes for your website": every open fix the room found (page audit + city pages), and ONE prompt the client pastes
// into their own coding agent (Claude Code, Cursor, Copilot) or sends to their developer. Saved rows only.

import { Check, ChevronDown, ChevronRight, ClipboardCopy, Wrench } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, CardHeader } from "@/components/ui";
import { useFixPrompt } from "@/lib/aentazo-api";
import { useToast } from "@/lib/toast";

export function FixPromptCard({ teamKey }: { teamKey: string }) {
  const q = useFixPrompt(teamKey);
  const toast = useToast();
  const [copied, setCopied] = useState(false);
  const [open, setOpen] = useState(false);
  const d = q.data;
  if (!d || !d.prompt) return null;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(d.prompt);
      setCopied(true);
      toast.success("Prompt copied", "Paste it into Claude Code, Cursor or send it to your developer.");
      setTimeout(() => setCopied(false), 2500);
    } catch {
      toast.error("Could not copy", "Select the prompt below and copy it by hand.");
      setOpen(true);
    }
  };
  const s = d.summary;
  return (
    <Card>
      <CardHeader
        title="Fixes for your website"
        subtitle="Everything the agents found that needs a change in your website's code, as one prompt for your coding agent or developer."
        actions={
          <Button variant="primary" size="sm" icon={copied ? <Check className="size-3.5" /> : <ClipboardCopy className="size-3.5" />} onClick={copy}>
            {copied ? "Copied" : "Copy prompt"}
          </Button>
        }
      />
      <div className="flex flex-wrap items-center gap-2 px-4 pb-3 text-[12.5px]">
        <Wrench className="size-3.5 text-muted" aria-hidden />
        <span className="text-ink">{s.pages} page{s.pages === 1 ? "" : "s"} to fix</span>
        {s.critical ? <Badge tone="bad">{s.critical} critical</Badge> : null}
        {s.major ? <Badge tone="warn">{s.major} major</Badge> : null}
        {s.minor ? <Badge>{s.minor} minor</Badge> : null}
        {s.city_pages ? <Badge tone="accent">{s.city_pages} city page{s.city_pages === 1 ? "" : "s"}</Badge> : null}
      </div>
      <ol className="mx-4 mb-3 list-decimal space-y-0.5 pl-5 text-[12.5px] text-ink-2">
        <li>Copy the prompt.</li>
        <li>Paste it into Claude Code, Cursor or Copilot in your website&apos;s project (or send it to your developer).</li>
        <li>Deploy the changes.</li>
        <li>Run the room again: the agents check the live pages and this list gets shorter.</li>
      </ol>
      <div className="border-t border-line px-4 py-2.5">
        <button type="button" onClick={() => setOpen(!open)} className="inline-flex items-center gap-1 text-[12.5px] font-medium text-ink-2 hover:text-ink">
          {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />} {open ? "Hide" : "Show"} the prompt
        </button>
        {open ? (
          <pre className="mt-2 max-h-96 overflow-auto rounded-lg border border-line bg-surface-2 p-3 font-mono text-[12px] leading-relaxed whitespace-pre-wrap text-ink">
            {d.prompt}
          </pre>
        ) : null}
      </div>
    </Card>
  );
}
