export type WorkflowPack = { id: string; slug: string; version: string; name: string; installed: boolean };
export type Workflow = {
  id: string;
  name: string;
  enabled: boolean;
  workflow_id: string;
  slug: string;
  version_id: string;
  version: number;
  description: string;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  graph: Record<string, unknown>;
  config: Record<string, unknown>;
};
export type WorkflowRun = {
  id: string;
  tenant_workflow_id: string;
  workflow_version_id: string;
  status: "queued" | "running" | "waiting_approval" | "completed" | "failed" | "rejected" | "cancelled";
  trigger_type: string;
  input: Record<string, unknown>;
  output: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};
export type WorkflowStepRun = {
  step_key: string;
  step_type: string;
  status: string;
  input: Record<string, unknown> | null;
  output: Record<string, unknown> | null;
  error: string | null;
  attempts: number;
};
export type Approval = {
  id: string;
  step_key: string;
  status: "pending" | "approved" | "rejected";
  requested_action: Record<string, unknown> | null;
  decision_note: string | null;
};
export type WorkflowRunDetail = { run: WorkflowRun; steps: WorkflowStepRun[]; approvals: Approval[] };
export type ToolDefinition = {
  slug: string;
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  permission_scope: string;
  side_effect: string;
  approval_required: boolean;
  timeout_seconds: number;
};
export type AgentVersion = {
  id: string;
  version: string;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  model_policy: Record<string, unknown>;
  allowed_tools: string[];
  execution_type: string;
  timeout_seconds: number;
  retry_limit: number;
  token_limit: number;
  approval_required: boolean;
  lifecycle: string;
};
export type AgentDefinition = {
  id: string;
  slug: string;
  name: string;
  description: string;
  lifecycle: string;
  enabled: boolean;
  tenant_agent_id: string | null;
  config: Record<string, unknown>;
  versions: AgentVersion[];
};
export type WebhookSubscription = { id: string; name: string; url: string; events: string[]; enabled: boolean; last_delivered_at: string | null };
export type WebhookDelivery = { id: string; subscription_id: string; event_type: string; event_id: string; status: string; attempts: number; response_status: number | null; last_error: string | null; created_at: string; delivered_at: string | null };

export type McpServerInfo = { name: string; version: string };
export type McpTool = { name: string; description: string; inputSchema: Record<string, unknown> };
export type McpContent = { content: Array<{ type: "text"; text: string }>; structuredContent?: Record<string, unknown> };
export type McpError = { code: number; message: string; data?: unknown };
export type McpResponse<T = unknown> = { jsonrpc: "2.0"; id: string | number | null; result?: T; error?: McpError };

export type ApprovalDecision = "approve" | "reject";

export type ClientOptions = {
  /** API root, e.g. https://layerflow.example/api/v1 */
  baseUrl: string;
  /** Server-side API credential. Do not expose this value to browser bundles. */
  apiKey: string;
  fetch?: typeof fetch;
};

export class LayerFlowError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "LayerFlowError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export class LayerFlowClient {
  private readonly options: ClientOptions;
  private readonly requestFetch: typeof fetch;
  private readonly baseUrl: string;
  private mcpRequestId = 0;

  constructor(options: ClientOptions) {
    this.options = options;
    this.requestFetch = options.fetch ?? fetch;
    this.baseUrl = options.baseUrl.replace(/\/$/, "");
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await this.requestFetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        Authorization: `Bearer ${this.options.apiKey}`,
        ...init.headers,
      },
      cache: "no-store",
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = body?.error ?? {};
      throw new LayerFlowError(response.status, error.code ?? "http_error", error.message ?? `Request failed (${response.status})`, error.details);
    }
    return body as T;
  }

  async listWorkflowPacks(): Promise<{ items: WorkflowPack[] }> {
    return this.request("/workflow-packs");
  }

  async listWorkflows(): Promise<{ items: Workflow[] }> {
    return this.request("/workflows");
  }

  async listTools(): Promise<{ items: ToolDefinition[] }> {
    return this.request("/tools");
  }

  async listAgents(): Promise<{ items: AgentDefinition[] }> {
    return this.request("/agents");
  }

  async startRun(workflowId: string, input: Record<string, unknown>, idempotencyKey?: string): Promise<{ run: WorkflowRun; deduplicated: boolean }> {
    return this.request(`/workflows/${encodeURIComponent(workflowId)}/runs`, {
      method: "POST",
      body: JSON.stringify({ input, idempotency_key: idempotencyKey }),
    });
  }

  async listRuns(): Promise<{ items: WorkflowRun[] }> {
    return this.request("/runs");
  }

  async getRun(runId: string): Promise<WorkflowRunDetail> {
    return this.request(`/runs/${encodeURIComponent(runId)}`);
  }

  /** Requires an API key with the `workflow.approve` scope. */
  async decideApproval(runId: string, approvalId: string, decision: ApprovalDecision, note?: string): Promise<{ run: WorkflowRun; approval_status: Approval["status"] }> {
    return this.request(`/runs/${encodeURIComponent(runId)}/approvals/${encodeURIComponent(approvalId)}`, {
      method: "POST",
      body: JSON.stringify({ decision, note: note ?? null }),
    });
  }

  async listWebhookSubscriptions(): Promise<{ items: WebhookSubscription[] }> {
    return this.request("/settings/webhooks");
  }

  async listWebhookDeliveries(): Promise<{ items: WebhookDelivery[] }> {
    return this.request("/settings/webhooks/deliveries");
  }

  /**
   * Send one JSON-RPC 2.0 request to the workspace MCP endpoint.
   * JSON-RPC level failures (unknown method/tool, invalid params) reject with a
   * `LayerFlowError` whose `code` is prefixed with `mcp_` and whose `status` is 200
   * because the MCP transport itself succeeded.
   */
  async mcp<T = unknown>(method: string, params: Record<string, unknown> = {}): Promise<T> {
    const response = await this.request<McpResponse<T>>("/mcp", {
      method: "POST",
      body: JSON.stringify({ jsonrpc: "2.0", id: `sdk-${++this.mcpRequestId}`, method, params }),
    });
    if (response.error) {
      throw new LayerFlowError(200, `mcp_${response.error.code}`, response.error.message, response.error.data);
    }
    return response.result as T;
  }

  async mcpListTools(): Promise<{ tools: McpTool[] }> {
    return this.mcp("tools/list");
  }

  /** Call an MCP tool. `start_workflow` additionally needs the `workflow.run` scope. */
  async mcpCallTool<T = McpContent>(name: string, args: Record<string, unknown> = {}): Promise<T> {
    return this.mcp<T>("tools/call", { name, arguments: args });
  }
}
