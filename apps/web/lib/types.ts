// Session + health types (GET /auth/me, GET /health). Workspace, agent, run and room types live in
// platform-types.ts, platform-ops-types.ts and aentazo-types.ts.
import type { MeExtras } from "./platform-ops-types";
import type { Module, WorkspaceLite } from "./platform-types";

export type Role = "owner" | "editor" | "reviewer";
export type HealthStatus = "ok" | "degraded" | "down" | "stale" | "unknown";

export interface User {
  id: string;
  email: string;
  name: string;
  role: Role;
  /** Platform operator: may open every workspace (platform API). */
  is_platform_admin?: boolean;
}

export interface TenantInfo {
  id: string;
  slug: string;
  name: string;
  domain: string | null;
  timezone: string;
  site_url: string | null;
  modules?: Module[];
  industry?: string;
  brand_color?: string;
}

export interface Me extends MeExtras {
  user: User;
  tenant: TenantInfo;
  csrf_token: string | null;
  provider: string;
  /** Every workspace this user may open (workspace switcher). */
  workspaces?: WorkspaceLite[];
}

export interface ModelHealth {
  status: HealthStatus;
  provider: string;
  base_url: string | null;
  models: string[];
  configured: string[];
  missing: string[];
  latency_ms: number | null;
  detail: string | null;
  is_mock: boolean;
}

export interface WorkerHealth {
  status: HealthStatus;
  last_seen: string | null;
  age_s?: number;
  workers: number;
  running?: Record<string, string>;
  detail?: string;
}

/** GET /settings/models — instance model roles, this workspace's overrides and what is in effect. */
export interface ModelsView {
  provider: string;
  base_url: string | null;
  reachable: boolean;
  available: string[]; // models the endpoint reports (e.g. `ollama list`)
  defaults: { fast: string; writer: string; embed: string; vision: string; num_ctx: number; timeout_s: number; concurrency: number };
  workspace: { fast: string | null; writer: string | null }; // this workspace's overrides (null = instance default)
  effective: { fast: string; writer: string };
  detail: string | null;
}

/** POST /settings/models body: set (string) or clear ("" / null) this workspace's override per role. */
export interface ModelsUpdate {
  fast?: string | null;
  writer?: string | null;
}

export interface Health {
  status: HealthStatus;
  checks: {
    database: { status: HealthStatus; latency_ms?: number; backend?: "sqlite" | "neon" | "postgresql" | string; detail?: string };
    model?: ModelHealth;
    worker?: WorkerHealth;
    disk?: { status: HealthStatus; total_gb: number; free_gb: number; used_pct: number };
  };
  version: string;
  time: string;
}
