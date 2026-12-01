"use client";
// Data hooks for the workspace brain (memory, skills, conversations, settings, chat). Real backend data only.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { del, get, patch, post } from "./api";
import type {
  BrainSettings,
  ChatRequest,
  ChatResponse,
  Memory,
  SearchHit,
  Session,
  SessionDetail,
  Skill,
  SkillVersion,
} from "./brain-types";

export const brainKeys = {
  all: ["brain"] as const,
  memory: (scope?: string) => ["brain", "memory", scope ?? "all"] as const,
  skills: ["brain", "skills"] as const,
  skillVersions: (id: string) => ["brain", "skills", id, "versions"] as const,
  sessions: (scope?: string) => ["brain", "sessions", scope ?? "all"] as const,
  session: (id: string) => ["brain", "session", id] as const,
  search: (q: string) => ["brain", "search", q] as const,
  settings: ["brain", "settings"] as const,
};

/* ---------------- memory ---------------- */
export function useMemories(scope?: string) {
  return useQuery({
    queryKey: brainKeys.memory(scope),
    queryFn: async () => (await get<{ items: Memory[] }>("/brain/memory", { scope })).items,
  });
}

function useInvalidateBrain() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: brainKeys.all });
}

export function useAddMemory() {
  const invalidate = useInvalidateBrain();
  return useMutation({
    mutationFn: (body: { scope: string; kind: string; text: string }) => post<Memory>("/brain/memory", body),
    onSuccess: invalidate,
  });
}

export function useUpdateMemory() {
  const invalidate = useInvalidateBrain();
  return useMutation({
    mutationFn: ({ id, ...body }: { id: string; text?: string; kind?: string }) => patch<Memory>(`/brain/memory/${id}`, body),
    onSuccess: invalidate,
  });
}

export function useRemoveMemory() {
  const invalidate = useInvalidateBrain();
  return useMutation({ mutationFn: (id: string) => del<void>(`/brain/memory/${id}`), onSuccess: invalidate });
}

export function useDecideMemory() {
  const invalidate = useInvalidateBrain();
  return useMutation({
    mutationFn: ({ id, approve }: { id: string; approve: boolean }) => post<Memory>(`/brain/memory/${id}/${approve ? "approve" : "reject"}`, {}),
    onSuccess: invalidate,
  });
}

/* ---------------- skills ---------------- */
export function useSkills() {
  return useQuery({ queryKey: brainKeys.skills, queryFn: async () => (await get<{ items: Skill[] }>("/brain/skills")).items });
}

export function useSkillVersions(id: string | null) {
  return useQuery({
    queryKey: brainKeys.skillVersions(id ?? "none"),
    queryFn: async () => (await get<{ items: SkillVersion[] }>(`/brain/skills/${id}/versions`)).items,
    enabled: Boolean(id),
  });
}

export interface SkillWrite {
  name: string;
  title: string;
  description: string;
  body: string;
  agents: string[];
}

export function useCreateSkill() {
  const invalidate = useInvalidateBrain();
  return useMutation({ mutationFn: (body: SkillWrite) => post<Skill>("/brain/skills", body), onSuccess: invalidate });
}

export function useUpdateSkill() {
  const invalidate = useInvalidateBrain();
  return useMutation({
    mutationFn: ({ id, ...body }: { id: string } & Partial<Omit<SkillWrite, "name">> & { note?: string }) => patch<Skill>(`/brain/skills/${id}`, body),
    onSuccess: invalidate,
  });
}

export function useDeleteSkill() {
  const invalidate = useInvalidateBrain();
  return useMutation({ mutationFn: (id: string) => del<void>(`/brain/skills/${id}`), onSuccess: invalidate });
}

export function useRestoreSkill() {
  const invalidate = useInvalidateBrain();
  return useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) => post<Skill>(`/brain/skills/${id}/versions/${version}/restore`, {}),
    onSuccess: invalidate,
  });
}

export function useApproveSkill() {
  const invalidate = useInvalidateBrain();
  return useMutation({ mutationFn: (id: string) => post<Skill>(`/brain/skills/${id}/approve`, {}), onSuccess: invalidate });
}

/* ---------------- conversations ---------------- */
export function useSessions(scope?: string) {
  return useQuery({
    queryKey: brainKeys.sessions(scope),
    queryFn: async () => (await get<{ items: Session[] }>("/brain/sessions", { scope })).items,
  });
}

export function useSession(id: string | null) {
  return useQuery({
    queryKey: brainKeys.session(id ?? "none"),
    queryFn: () => get<SessionDetail>(`/brain/sessions/${id}`),
    enabled: Boolean(id),
  });
}

export function useBrainSearch(q: string) {
  const term = q.trim();
  return useQuery({
    queryKey: brainKeys.search(term),
    queryFn: async () => (await get<{ items: SearchHit[] }>("/brain/search", { q: term })).items,
    enabled: term.length >= 2,
  });
}

/* ---------------- settings ---------------- */
export function useBrainSettings() {
  return useQuery({ queryKey: brainKeys.settings, queryFn: () => get<BrainSettings>("/brain/settings") });
}

export function useUpdateBrainSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<BrainSettings>) => patch<BrainSettings>("/brain/settings", body),
    onSuccess: (data) => qc.setQueryData(brainKeys.settings, data),
  });
}

/* ---------------- chat ---------------- */
export function useChat() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ChatRequest) => post<ChatResponse>("/brain/chat", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["brain", "sessions"] });
      qc.invalidateQueries({ queryKey: ["brain", "memory"] });
      qc.invalidateQueries({ queryKey: brainKeys.skills });
    },
  });
}
