"use client";

// Memory & skills: what the agents remember, the procedures they follow, past conversations and how they learn.
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ConversationsTab } from "@/components/brain/conversations-tab";
import { MemoryTab } from "@/components/brain/memory-tab";
import { SettingsTab } from "@/components/brain/settings-tab";
import { SkillsTab } from "@/components/brain/skills-tab";
import { PageHeader, SkeletonRows, Tabs } from "@/components/ui";
import { useMemories, useSkills } from "@/lib/brain-api";

type Tab = "memory" | "skills" | "conversations" | "settings";
const TABS: Tab[] = ["memory", "skills", "conversations", "settings"];

function BrainView() {
  const search = useSearchParams();
  const router = useRouter();
  const raw = search.get("tab");
  const tab: Tab = TABS.includes(raw as Tab) ? (raw as Tab) : "memory";
  const memories = useMemories();
  const skills = useSkills();
  const pendingMemory = (memories.data ?? []).filter((m) => m.status === "pending").length;
  const pendingSkills = (skills.data ?? []).filter((s) => s.status === "pending").length;

  return (
    <div className="w-full max-w-none space-y-3.5">
      <PageHeader
        title="Memory & skills"
        subtitle="What your agents remember about this workspace, the procedures they follow, and every conversation you had with them. Agents read memory and skills before each run and chat."
      />
      <Tabs<Tab>
        tabs={[
          { value: "memory", label: "Memory", count: pendingMemory || undefined },
          { value: "skills", label: "Skills", count: pendingSkills || undefined },
          { value: "conversations", label: "Conversations" },
          { value: "settings", label: "Settings" },
        ]}
        value={tab}
        onChange={(v) => router.replace(`/brain?tab=${v}`, { scroll: false })}
      />
      {tab === "memory" ? <MemoryTab /> : null}
      {tab === "skills" ? <SkillsTab /> : null}
      {tab === "conversations" ? <ConversationsTab /> : null}
      {tab === "settings" ? <SettingsTab /> : null}
    </div>
  );
}

export default function BrainPage() {
  return (
    <Suspense fallback={<SkeletonRows rows={8} />}>
      <BrainView />
    </Suspense>
  );
}
