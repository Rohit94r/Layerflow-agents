"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Card, CardHeader, ErrorState, Field, Input, Select, Skeleton, Textarea } from "@/components/ui";
import { errorMessage, get, post, put } from "@/lib/api";
import { useAction } from "@/lib/hooks";

export type WorkflowSummary = {
  id: string;
  slug: string;
  name: string;
  enabled: boolean;
  version: number;
  workflow_id: string;
  version_id: string;
  graph: Graph;
  input_schema?: Record<string, unknown>;
  output_schema?: Record<string, unknown>;
  config?: { allowed_scopes?: string[] };
  description?: string;
};

type StepType = "tool" | "agent" | "condition" | "approval" | "end";
type GraphStep = {
  id: string;
  type: StepType;
  tool?: string;
  agent?: string;
  input?: Record<string, unknown>;
  next?: string;
  if_true?: string;
  if_false?: string;
  operator?: string;
  output_from?: string;
};
type Graph = { start: string; steps: GraphStep[] };
type Tool = { slug: string; name: string; description: string; side_effect?: string; approval_required?: boolean; timeout_seconds?: number };
type AgentSummary = { slug: string; name: string; description: string; enabled: boolean };

type DraftStep = {
  id: string;
  type: StepType;
  tool: string;
  agent: string;
  inputText: string;
  next: string;
  ifTrue: string;
  ifFalse: string;
  operator: string;
  outputFrom: string;
};

const OPERATORS = ["equals", "not_equals", "contains", "truthy", "greater_than"] as const;

const DEFAULT_INPUT = '{\n  "object": "$input.data",\n  "fields": []\n}';

function slugify(value: string) {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

function defaultSteps(): DraftStep[] {
  return [
    { id: "project", type: "tool", tool: "data.select_fields", agent: "agent.json_transform", inputText: DEFAULT_INPUT, next: "done", ifTrue: "", ifFalse: "", operator: "equals", outputFrom: "" },
    { id: "done", type: "end", tool: "", agent: "agent.json_transform", inputText: "{}", next: "", ifTrue: "", ifFalse: "", operator: "equals", outputFrom: "project" },
  ];
}

function toDraft(step: GraphStep): DraftStep {
  return {
    id: step.id,
    type: step.type,
    tool: step.tool ?? "data.select_fields",
    agent: step.agent ?? "agent.json_transform",
    inputText: JSON.stringify(step.input ?? {}, null, 2),
    next: step.next ?? "",
    ifTrue: step.if_true ?? "",
    ifFalse: step.if_false ?? "",
    operator: step.operator ?? "equals",
    outputFrom: step.output_from ?? "",
  };
}

function fromGraph(graph: Graph | undefined): DraftStep[] {
  if (!graph?.steps?.length) return defaultSteps();
  return graph.steps.map(toDraft);
}

function buildGraph(steps: DraftStep[]): { graph: Graph; error: string | null } {
  const ids = steps.map((step) => step.id.trim());
  if (new Set(ids).size !== ids.length) return { graph: { start: ids[0] ?? "", steps: [] }, error: "Step IDs must be unique" };
  try {
    const graphSteps: GraphStep[] = steps.map((step) => {
      const id = step.id.trim();
      if (!id) throw new Error("Every step needs an ID");
      const input = step.inputText.trim() ? JSON.parse(step.inputText) as Record<string, unknown> : {};
      if (step.type === "tool") {
        if (!step.tool) throw new Error(`Step '${id}' needs a tool`);
        return { id, type: step.type, tool: step.tool, input, next: step.next };
      }
      if (step.type === "agent") {
        if (!step.agent) throw new Error(`Step '${id}' needs an agent`);
        return { id, type: step.type, agent: step.agent, input, next: step.next };
      }
      if (step.type === "condition") {
        return { id, type: step.type, input, operator: step.operator, if_true: step.ifTrue, if_false: step.ifFalse };
      }
      if (step.type === "approval") return { id, type: step.type, input, next: step.next };
      return { id, type: step.type, output_from: step.outputFrom || undefined };
    });
    return { graph: { start: ids[0] ?? "", steps: graphSteps }, error: null };
  } catch (error) {
    return { graph: { start: ids[0] ?? "", steps: [] }, error: error instanceof Error ? error.message : "Graph is not valid JSON" };
  }
}

export function WorkflowBuilder({ editing, onSaved, onCancel }: { editing: WorkflowSummary | null; onSaved?: () => void; onCancel?: () => void }) {
  const tools = useQuery({ queryKey: ["tools"], queryFn: () => get<{ items: Tool[] }>("/tools") });
  const agents = useQuery({ queryKey: ["agent-definitions"], queryFn: () => get<{ items: AgentSummary[] }>("/agents") });
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [steps, setSteps] = useState<DraftStep[]>(defaultSteps);
  const [validation, setValidation] = useState<{ ok: boolean; message: string } | null>(null);

  useEffect(() => {
    if (editing) {
      setName(editing.name);
      setSlug(editing.slug);
      setDescription(editing.description ?? "");
      setSteps(fromGraph(editing.graph));
    } else {
      setName("");
      setSlug("");
      setDescription("");
      setSteps(defaultSteps());
    }
    setValidation(null);
  }, [editing]);

  const patch = (index: number, next: Partial<DraftStep>) => setSteps((current) => current.map((step, i) => i === index ? { ...step, ...next } : step));
  const move = (index: number, delta: number) => setSteps((current) => {
    const target = index + delta;
    if (target < 0 || target >= current.length) return current;
    const copy = [...current];
    [copy[index], copy[target]] = [copy[target], copy[index]];
    return copy;
  });
  const remove = (index: number) => setSteps((current) => current.filter((_, i) => i !== index));
  const add = (type: StepType) => setSteps((current) => [...current, {
    id: type === "end" ? `end_${current.length + 1}` : `step_${current.length + 1}`,
    type,
    tool: "data.select_fields",
    agent: "agent.json_transform",
    inputText: type === "condition" ? '{\n  "left": "$input.value",\n  "right": true\n}' : "{}",
    next: type === "end" ? "" : current[0]?.id ?? "",
    ifTrue: type === "condition" ? current[0]?.id ?? "" : "",
    ifFalse: type === "condition" ? current[0]?.id ?? "" : "",
    operator: "equals",
    outputFrom: type === "end" ? current[0]?.id ?? "" : "",
  }]);

  const validate = useAction(async () => {
    const built = buildGraph(steps);
    if (built.error) throw new Error(built.error);
    return post<{ ok: boolean; step_count: number }>("/workflows/validate", {
      graph: built.graph,
      input_schema: editing?.input_schema ?? { type: "object" },
      output_schema: editing?.output_schema ?? { type: "object" },
    });
  }, {
    silent: true,
    onSuccess: (result) => setValidation({ ok: true, message: `Graph is valid · ${result.step_count} steps` }),
    onError: (error) => setValidation({ ok: false, message: errorMessage(error) }),
  });

  const publish = useAction(async () => {
    const built = buildGraph(steps);
    if (built.error) throw new Error(built.error);
    const body = {
      slug,
      name,
      description,
      input_schema: editing?.input_schema ?? { type: "object" },
      output_schema: editing?.output_schema ?? { type: "object" },
      graph: built.graph,
      allowed_scopes: editing?.config?.allowed_scopes ?? ["workflow.data.read"],
    };
    return editing ? put<{ version: number }>(`/workflows/${editing.id}`, body) : post<{ version: number }>("/workflows", body);
  }, {
    success: (result) => editing ? `Workflow version ${result.version} published` : "Workflow published",
    invalidate: [["workflows"]],
    onSuccess: () => {
      setValidation({ ok: true, message: "Published and validated by the server" });
      if (!editing) {
        setName("");
        setSlug("");
        setDescription("");
        setSteps(defaultSteps());
      }
      onSaved?.();
    },
    onError: (error) => setValidation({ ok: false, message: errorMessage(error) }),
  });

  const edgeOptions = (currentId: string) => steps.filter((step) => step.id !== currentId).map((step) => <option key={step.id} value={step.id}>{step.id}</option>);
  const start = steps[0]?.id ?? "—";

  return <div id="workflow-builder" className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
    <Card>
      <CardHeader
        title={editing ? `Edit ${editing.name}` : "Visual workflow builder"}
        subtitle={editing ? `Publishing creates version ${editing.version + 1}. Existing runs keep their pinned version.` : "Compose a constrained DAG from registered tools. The server validates the graph, schemas and tool allowlist before publishing."}
        actions={editing ? <Button size="xs" onClick={onCancel}>Cancel edit</Button> : null}
      />
      <div className="space-y-4 p-4">
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="Workflow name">
            <Input value={name} onChange={(e) => { setName(e.target.value); if (!editing) setSlug(slugify(e.target.value)); }} />
          </Field>
          <Field label="Stable slug" hint={editing ? "The slug cannot change after creation" : "Lowercase letters, numbers and hyphens"}>
            <Input value={slug} onChange={(e) => setSlug(e.target.value)} disabled={Boolean(editing)} />
          </Field>
          <Field label="Description" className="md:col-span-2">
            <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What this workflow does and when to run it" />
          </Field>
        </div>

        <div className="space-y-3">
          {steps.map((step, index) => {
            const tool = tools.data?.items.find((item) => item.slug === step.tool);
            return <div key={index} className="relative pl-8">
              <span className="absolute top-3 left-0 flex size-6 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent">{index + 1}</span>
              {index < steps.length - 1 ? <span className="absolute top-9 left-3 h-[calc(100%-1.5rem)] w-px bg-line" aria-hidden /> : null}
              <div className="rounded-lg border border-line bg-surface-2/40 p-3">
                <div className="mb-3 flex flex-wrap items-center gap-2">
                  <Badge tone={step.type === "end" ? "ok" : step.type === "approval" ? "warn" : "accent"}>{step.type}</Badge>
                  <Input value={step.id} onChange={(e) => patch(index, { id: e.target.value })} className="h-7 w-40 font-mono text-xs" aria-label={`Step ${index + 1} ID`} />
                  <Select value={step.type} onChange={(e) => patch(index, { type: e.target.value as StepType })} className="h-7 w-32 text-xs" aria-label={`Step ${index + 1} type`}>
                    <option value="tool">Tool</option>
                    <option value="agent">Agent</option>
                    <option value="condition">Condition</option>
                    <option value="approval">Approval</option>
                    <option value="end">End</option>
                  </Select>
                  {tool?.approval_required ? <Badge tone="warn">approval required</Badge> : null}
                  {tool?.side_effect && tool.side_effect !== "read" ? <Badge tone="warn">{tool.side_effect}</Badge> : null}
                  <div className="ml-auto flex items-center gap-1">
                    <Button size="xs" variant="ghost" onClick={() => move(index, -1)} disabled={index === 0} aria-label="Move step up"><ArrowUp className="size-3.5" /></Button>
                    <Button size="xs" variant="ghost" onClick={() => move(index, 1)} disabled={index === steps.length - 1} aria-label="Move step down"><ArrowDown className="size-3.5" /></Button>
                    <Button size="xs" variant="ghost" onClick={() => remove(index)} disabled={steps.length <= 1} aria-label="Remove step"><Trash2 className="size-3.5" /></Button>
                  </div>
                </div>
                <div className="grid gap-3 md:grid-cols-2">
                  {step.type === "tool" ? <>
                    <Field label="Registered tool">
                      <Select value={step.tool} onChange={(e) => patch(index, { tool: e.target.value })}>
                        {tools.isPending ? <option value="">Loading tools…</option> : null}
                        {tools.data?.items.map((item) => <option key={item.slug} value={item.slug}>{item.slug} — {item.name}</option>)}
                      </Select>
                    </Field>
                    <Field label="Next step"><Select value={step.next} onChange={(e) => patch(index, { next: e.target.value })}><option value="">Select step</option>{edgeOptions(step.id)}</Select></Field>
                  </> : null}
                  {step.type === "agent" ? <>
                    <Field label="Registered agent">
                      <Select value={step.agent} onChange={(e) => patch(index, { agent: e.target.value })}>
                        {agents.data?.items.map((item) => <option key={item.slug} value={item.slug}>{item.slug} — {item.name}</option>)}
                        {!agents.data?.items.length ? <option value="agent.json_transform">agent.json_transform</option> : null}
                      </Select>
                    </Field>
                    <Field label="Next step"><Select value={step.next} onChange={(e) => patch(index, { next: e.target.value })}><option value="">Select step</option>{edgeOptions(step.id)}</Select></Field>
                  </> : null}
                  {step.type === "condition" ? <>
                    <Field label="Operator">
                      <Select value={step.operator} onChange={(e) => patch(index, { operator: e.target.value })}>{OPERATORS.map((operator) => <option key={operator} value={operator}>{operator}</option>)}</Select>
                    </Field>
                    <div />
                    <Field label="If true"><Select value={step.ifTrue} onChange={(e) => patch(index, { ifTrue: e.target.value })}><option value="">Select step</option>{edgeOptions(step.id)}</Select></Field>
                    <Field label="If false"><Select value={step.ifFalse} onChange={(e) => patch(index, { ifFalse: e.target.value })}><option value="">Select step</option>{edgeOptions(step.id)}</Select></Field>
                  </> : null}
                  {step.type === "approval" ? <Field label="Next step" className="md:col-span-2"><Select value={step.next} onChange={(e) => patch(index, { next: e.target.value })}><option value="">Select step</option>{edgeOptions(step.id)}</Select></Field> : null}
                  {step.type === "end" ? <Field label="Output from step" className="md:col-span-2"><Select value={step.outputFrom} onChange={(e) => patch(index, { outputFrom: e.target.value })}><option value="">All step outputs</option>{edgeOptions(step.id)}</Select></Field> : null}
                  {step.type !== "end" ? <Field label="Step input JSON" className="md:col-span-2" hint='References use "$input.<path>" or "$steps.<step_id>.<path>".'>
                    <Textarea rows={4} className="font-mono text-xs" value={step.inputText} onChange={(e) => patch(index, { inputText: e.target.value })} aria-label={`Step ${index + 1} input JSON`} />
                  </Field> : null}
                </div>
                {tool?.description ? <p className="mt-2 text-xs text-muted">{tool.description}{tool.timeout_seconds ? ` · timeout ${tool.timeout_seconds}s` : ""}</p> : null}
              </div>
            </div>;
          })}
        </div>

        <div className="flex flex-wrap gap-2">
          {(["tool", "agent", "condition", "approval", "end"] as StepType[]).map((type) => <Button key={type} size="xs" icon={<Plus className="size-3" />} onClick={() => add(type)}>Add {type}</Button>)}
        </div>
        {validation ? <p className={`rounded px-3 py-2 text-xs ${validation.ok ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad"}`} role="status">{validation.message}</p> : null}
      </div>
    </Card>

    <Card className="h-fit lg:sticky lg:top-20">
      <CardHeader title="Graph preview" subtitle={`${steps.length} steps · start: ${start}`} />
      <div className="space-y-3 p-4">
        {steps.map((step, index) => <div key={index} className="rounded-md border border-line px-2.5 py-2 font-mono text-[11px]">
          <p className="flex items-center gap-1.5 text-ink"><Badge tone={step.type === "end" ? "ok" : "neutral"}>{step.type}</Badge>{step.id || "unnamed"}</p>
          {step.type === "condition" ? <p className="mt-1 text-muted">true → {step.ifTrue || "?"} · false → {step.ifFalse || "?"}</p> : step.type === "end" ? <p className="mt-1 text-muted">output_from → {step.outputFrom || "all steps"}</p> : <p className="mt-1 text-muted">next → {step.next || "?"}</p>}
        </div>)}
        <div className="flex flex-wrap gap-2 border-t border-line pt-3">
          <Button loading={validate.isPending} onClick={() => validate.mutate(undefined)} disabledReason={tools.isError || agents.isError ? "Could not load tools or agents" : null}>Validate graph</Button>
          <Button variant="primary" loading={publish.isPending} onClick={() => publish.mutate(undefined)} disabledReason={!name.trim() || !slug.trim() ? "Enter a name and slug" : null}>{editing ? `Publish v${editing.version + 1}` : "Publish version 1"}</Button>
        </div>
        {tools.isError ? <ErrorState error={tools.error} onRetry={() => tools.refetch()} /> : null}
        {agents.isError ? <ErrorState error={agents.error} onRetry={() => agents.refetch()} /> : null}
        {tools.isPending ? <Skeleton className="h-6" /> : null}
      </div>
    </Card>
  </div>;
}
