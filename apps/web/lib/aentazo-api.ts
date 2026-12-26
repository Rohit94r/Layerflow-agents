"use client";
// Data hooks for the harness API (rooms, agents, keyword map, leads, onboarding). Real data only: every hook reads
// the backend; nothing is simulated in the browser.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { del, get, post, put } from "./api";
import type {
  AutopilotIn,
  AutorunIn,
  AutorunState,
  FleetOut,
  QuickSettingsOut,
  RoomReport,
  SiteChangesOut,
  TeamResults,
  AgentDetail,
  InstallReport,
  KeywordMapOut,
  LeadsOut,
  OnboardingApplyIn,
  OnboardingApplyOut,
  OnboardingDiscoverOut,
  OnboardingCatalog,
  OnboardingAnswers,
  OnboardingDraft,
  WorkspaceAsset,
  FixPromptOut,
  RegistryOut,
  RoomLive,
  TeamDetail,
  TeamSummary,
} from "./aentazo-types";

export const roomKeys = {
  registry: ["registry"] as const,
  teams: ["teams"] as const,
  team: (key: string) => ["teams", key] as const,
  live: (key: string, runId?: string | null) => ["teams", key, "live", runId ?? "latest"] as const,
  agent: (key: string) => ["registry", "agents", key] as const,
  keywordMap: ["seo", "keyword-map"] as const,
  leads: ["leads"] as const,
};

export function useRegistry() {
  return useQuery({ queryKey: roomKeys.registry, queryFn: () => get<RegistryOut>("/registry"), staleTime: 60_000 });
}

export function useTeams() {
  return useQuery({
    queryKey: roomKeys.teams,
    queryFn: async () => (await get<{ items: TeamSummary[] }>("/teams")).items,
    refetchInterval: 8_000,
  });
}

export function useTeam(key: string) {
  return useQuery({ queryKey: roomKeys.team(key), queryFn: () => get<TeamDetail>(`/teams/${key}`), refetchInterval: 8_000 });
}

/** Live room state: polls fast while something runs, slowly when idle. */
export function useRoomLive(key: string, runId?: string | null) {
  return useQuery({
    queryKey: roomKeys.live(key, runId),
    queryFn: () => get<RoomLive>(`/teams/${key}/live`, { run_id: runId ?? undefined }),
    refetchInterval: (q) => {
      const status = q.state.data?.run?.status;
      return status === "running" || status === "queued" ? 1_500 : 6_000;
    },
  });
}

export function useAgentDetail(key: string) {
  return useQuery({ queryKey: roomKeys.agent(key), queryFn: () => get<AgentDetail>(`/registry/agents/${key}`) });
}

export function useKeywordMap() {
  return useQuery({ queryKey: roomKeys.keywordMap, queryFn: () => get<KeywordMapOut>("/keyword-map") });
}

export function useLeads() {
  return useQuery({ queryKey: roomKeys.leads, queryFn: () => get<LeadsOut>("/leads"), refetchInterval: 15_000 });
}

export function useActivateTeam(key: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (overrides?: Record<string, Record<string, unknown>>) =>
      post<InstallReport>(`/teams/${key}/activate`, { overrides: overrides ?? {} }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: roomKeys.teams });
      qc.invalidateQueries({ queryKey: ["agents"] });
      qc.invalidateQueries({ queryKey: ["pipelines"] });
    },
  });
}

export function useOnboardingDiscover() {
  return useMutation({ mutationFn: (url: string) => post<OnboardingDiscoverOut>("/onboarding/discover", { url }) });
}

export function useOnboardingApply() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: OnboardingApplyIn) => post<OnboardingApplyOut>("/onboarding/apply", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: roomKeys.teams }),
  });
}

/** Rooms to offer in onboarding (installable + coming soon) and the answers of an earlier onboarding. */
export function useOnboardingCatalog() {
  return useQuery({ queryKey: ["onboarding", "catalog"] as const, queryFn: () => get<OnboardingCatalog>("/onboarding/catalog") });
}

/** Save the wizard half-way; nothing is activated. */
export function useOnboardingDraft() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { website: string; answers: OnboardingAnswers; rooms: string[]; step: number }) => post<{ draft: OnboardingDraft }>("/onboarding/draft", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["onboarding", "catalog"] }),
  });
}

/** The workspace's connections (status per kind), for the Lead Generation wizard's connections step. */
export function useWorkspaceConnections() {
  return useQuery({ queryKey: ["connections"] as const, queryFn: () => get<{ items: { id: string; name: string; kind: string; status: string }[] }>("/connections") });
}

/** Image and blog templates uploaded at onboarding. */
export function useOnboardingAssets() {
  return useQuery({ queryKey: ["onboarding", "assets"] as const, queryFn: () => get<{ items: WorkspaceAsset[]; max_per_kind: number }>("/onboarding/assets") });
}

export function useUploadAsset() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { kind: WorkspaceAsset["kind"]; filename: string; content_type: string; data_base64: string }) => post<WorkspaceAsset>("/onboarding/assets", body),
    onSettled: () => qc.invalidateQueries({ queryKey: ["onboarding", "assets"] }),
  });
}

export function useDeleteAsset() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => del<{ ok: boolean }>(`/onboarding/assets/${id}`),
    onSettled: () => qc.invalidateQueries({ queryKey: ["onboarding", "assets"] }),
  });
}

/** One prompt for the client's own coding agent with every open fix the room found (saved rows only). */
export function useFixPrompt(key: string, enabled = true) {
  return useQuery({
    queryKey: ["teams", key, "fix-prompt"] as const,
    queryFn: () => get<FixPromptOut>(`/teams/${key}/fix-prompt`),
    enabled,
    refetchInterval: 30_000,
  });
}

export function useTeamResults(key: string, enabled = true) {
  return useQuery({
    queryKey: ["teams", key, "results"] as const,
    queryFn: () => get<TeamResults>(`/teams/${key}/results`),
    enabled,
    refetchInterval: 10_000,
  });
}

/** What the room added to or changed on the website, newest first. */
export function useTeamChanges(key: string, enabled = true) {
  return useQuery({
    queryKey: ["teams", key, "changes"] as const,
    queryFn: () => get<SiteChangesOut>(`/teams/${key}/changes`),
    enabled,
    refetchInterval: 10_000,
  });
}

/** The latest finished run of the room, step by step in plain words. */
export function useTeamReport(key: string, enabled = true) {
  return useQuery({
    queryKey: ["teams", key, "report"] as const,
    queryFn: () => get<RoomReport>(`/teams/${key}/report`),
    enabled,
    refetchInterval: 15_000,
  });
}

export function useAutopilot(key: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AutopilotIn) => post<{ enabled: boolean; workflows: unknown[] }>(`/teams/${key}/autopilot`, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: roomKeys.teams });
      qc.invalidateQueries({ queryKey: ["pipelines"] });
    },
  });
}

export function useStopRoom(key: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => post<{ stopped: number }>(`/teams/${key}/stop`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["teams"] }),
  });
}

export function useFleet() {
  return useQuery({ queryKey: ["ops", "fleet"] as const, queryFn: () => get<FleetOut>("/ops/fleet"), refetchInterval: 4_000 });
}

export function useQuickSettings(key: string) {
  return useQuery({ queryKey: ["teams", key, "settings"] as const, queryFn: () => get<QuickSettingsOut>(`/teams/${key}/settings`) });
}

export function useSaveQuickSettings(key: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (values: Record<string, unknown>) => put<QuickSettingsOut>(`/teams/${key}/settings`, { values }),
    onSuccess: (r) => {
      qc.setQueryData(["teams", key, "settings"], r);
      qc.invalidateQueries({ queryKey: ["agents"] });
      qc.invalidateQueries({ queryKey: ["registry", "agents"] });
    },
  });
}

export function useAutorun(key: string, enabled = true) {
  return useQuery({
    queryKey: ["teams", key, "autorun"] as const,
    queryFn: () => get<AutorunState>(`/teams/${key}/autorun`),
    enabled,
    refetchInterval: 15_000,
  });
}

export function useSetAutorun(key: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AutorunIn) => put<AutorunState>(`/teams/${key}/autorun`, body),
    onSuccess: (data) => {
      qc.setQueryData(["teams", key, "autorun"], data);
      qc.invalidateQueries({ queryKey: roomKeys.teams });
      qc.invalidateQueries({ queryKey: ["pipelines"] });
    },
  });
}
