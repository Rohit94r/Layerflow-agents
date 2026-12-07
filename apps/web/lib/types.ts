// Session and health types. Mirrors GET /api/v1/auth/me and GET /api/v1/health.
// Platform types (agents, workflows, content, rooms…) live in platform-types.ts and platform-ops-types.ts.
import type { MeExtras } from "./platform-ops-types";
import type { Module, WorkspaceLite } from "./platform-types";

export type Role = "owner" | "editor" | "reviewer";
export type HealthStatus = "ok" | "degraded" | "down" | "stale" | "unknown";

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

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

export interface Health {
  status: HealthStatus;
  checks: {
    database: { status: HealthStatus; latency_ms?: number; backend?: string; detail?: string };
    model?: ModelHealth;
    worker?: WorkerHealth;
    disk?: { status: HealthStatus; total_gb: number; free_gb: number; used_pct: number };
  };
  version: string;
  time: string;
}
