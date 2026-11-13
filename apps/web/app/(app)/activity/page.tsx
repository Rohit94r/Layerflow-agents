"use client";

import { useState } from "react";
import { FilterChips } from "@/components/platform/kit";
import { EventTimeline, LiveBadge, useExecutionEvents } from "@/components/platform/live-events";
import { Card, PageHeader, Skeleton } from "@/components/ui";

type F = "all" | "steps" | "tools" | "problems";

export default function ActivityPage() {
  const { events, mode, loaded } = useExecutionEvents({}, { intervalMs: 1500 });
  const [f, setF] = useState<F>("all");
  const shown = events.filter((e) =>
    f === "all" ? true : f === "steps" ? e.type.startsWith("step.") || e.type.startsWith("run.") : f === "tools" ? e.type === "tool.called" || e.type === "tool.result" || e.type === "model.called" : e.level !== "info",
  );
  return (
    <div className="mx-auto max-w-[880px]">
      <PageHeader title="Activity" subtitle="Everything your agents do, across every workflow, as it happens." actions={<LiveBadge mode={mode} />} />
      <div className="mb-4">
        <FilterChips
          value={f}
          onChange={setF}
          options={[
            { value: "all", label: "All" },
            { value: "steps", label: "Runs & steps" },
            { value: "tools", label: "Tool & model calls" },
            { value: "problems", label: "Warnings & errors", count: events.filter((e) => e.level !== "info").length },
          ]}
        />
      </div>
      <Card className="p-5">{!loaded ? <Skeleton className="h-64" /> : <EventTimeline events={shown.slice(-200)} showAgent />}</Card>
    </div>
  );
}
