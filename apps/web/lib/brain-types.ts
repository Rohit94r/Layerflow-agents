// Wire format of the workspace brain API (apps/api/aentazo/api/brain.py, mounted at /api/v1/brain).
// Memory: short, bounded notes the agents read before they work (workspace / room / agent scope).
// Skills: reusable procedures (markdown) attached to agents, versioned. Sessions: chat conversations with the agents.
// Change both sides together.

/** "workspace", "room:<team key>" or "agent:<agent key>". */
export type BrainScope = string;

export type MemoryKind = "fact" | "preference" | "lesson" | (string & {});
export type MemoryStatus = "active" | "pending" | "rejected" | (string & {});

export interface Memory {
  id: string;
  scope: BrainScope;
  kind: MemoryKind;
  text: string;
  status: MemoryStatus;
  /** Where it came from: "user", "agent" (the chat agent), "learning" (after a run / a human decision), … */
  source?: string | null;
  created_at: string;
  updated_at?: string | null;
}

export type SkillStatus = "active" | "pending" | "archived" | (string & {});

export interface Skill {
  id: string;
  name: string; // slug, used as /name in chat
  title: string;
  description: string;
  body: string; // markdown procedure
  version: number;
  status: SkillStatus;
  agents: string[]; // agent keys the skill is attached to (empty = available to every agent)
  created_by?: string | null; // "user" | "agent" | email
  uses?: number | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface SkillVersion {
  version: number;
  body: string;
  note?: string | null;
  created_by?: string | null;
  created_at: string;
}

export interface Session {
  id: string;
  scope: BrainScope;
  title: string;
  created_at: string;
  updated_at?: string | null;
  message_count?: number | null;
}

export interface ChatStep {
  thought: string | null;
  tool: string | null;
  args?: Record<string, unknown> | null;
  result_summary: string | null;
  ok: boolean | null;
}

export interface ChatAction {
  kind: string; // "run_started", "memory_added", "skill_created", "schedule_set"
  label: string;
  link: string | null; // dashboard path, e.g. /runs/<id>
}

export interface Message {
  id: string;
  role: "user" | "assistant" | "tool" | "system" | (string & {});
  content: string;
  steps?: ChatStep[] | null;
  actions?: ChatAction[] | null;
  created_at: string;
}

/** POST /brain/chat */
export interface ChatRequest {
  scope: BrainScope;
  message: string;
  session_id?: string | null;
}

export interface ChatResponse {
  session_id: string;
  reply: string;
  steps: ChatStep[];
  actions: ChatAction[];
}

/** GET /brain/sessions/{id} */
export interface SessionDetail {
  session: Session;
  messages: Message[];
}

/** GET /brain/search?q= */
export interface SearchHit {
  session_id: string;
  message_id?: string | null;
  role?: string | null;
  snippet: string;
  title?: string | null;
  scope?: BrainScope | null;
  created_at?: string | null;
}

export interface BrainSettings {
  memory_write_approval: boolean;
  skill_write_approval: boolean;
  learning_enabled: boolean;
}

/** Character budgets of the memory injected into prompts (kept in sync with the backend). */
export const MEMORY_BUDGET = { workspace: 2200, scoped: 1400 } as const;

export function budgetOf(scope: BrainScope): number {
  return scope === "workspace" ? MEMORY_BUDGET.workspace : MEMORY_BUDGET.scoped;
}

export function scopeLabel(scope: BrainScope, names?: Record<string, string>): string {
  if (scope === "workspace") return "Whole workspace";
  const [kind, key] = scope.split(":", 2);
  const name = names?.[scope] ?? key ?? scope;
  if (kind === "room") return `Room · ${name}`;
  if (kind === "agent") return `Agent · ${name}`;
  return scope;
}
