import assert from "node:assert/strict";
import test from "node:test";

import { LayerFlowClient, LayerFlowError } from "../src/index.ts";

type Call = { url: string; init: RequestInit };

function client(handler: (call: Call) => Response | Promise<Response>) {
  const calls: Call[] = [];
  const instance = new LayerFlowClient({
    baseUrl: "https://agents.example.com/api/v1/",
    apiKey: "lf_test_key",
    fetch: (async (url: string | URL | Request, init?: RequestInit) => {
      const call = { url: String(url), init: init ?? {} };
      calls.push(call);
      return handler(call);
    }) as typeof fetch,
  });
  return { instance, calls };
}

function json(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), { status, headers: { "content-type": "application/json" } });
}

test("GET helpers send bearer auth, strip the trailing base slash and skip content-type", async () => {
  const { instance, calls } = client(() => json({ items: [{ id: "w1" }] }));

  const result = await instance.listWorkflows();

  assert.deepEqual(result, { items: [{ id: "w1" }] });
  assert.equal(calls[0].url, "https://agents.example.com/api/v1/workflows");
  assert.equal(calls[0].init.method, undefined);
  const headers = calls[0].init.headers as Record<string, string>;
  assert.equal(headers.Authorization, "Bearer lf_test_key");
  assert.equal(headers.Accept, "application/json");
  assert.equal(headers["Content-Type"], undefined);
  assert.equal(calls[0].init.cache, "no-store");
});

test("catalog helpers hit the documented tool and agent paths", async () => {
  const { instance, calls } = client(() => json({ items: [] }));

  await instance.listTools();
  await instance.listAgents();
  await instance.listRuns();
  await instance.getRun("run/with spaces");

  assert.deepEqual(
    calls.map((call) => call.url),
    [
      "https://agents.example.com/api/v1/tools",
      "https://agents.example.com/api/v1/agents",
      "https://agents.example.com/api/v1/runs",
      "https://agents.example.com/api/v1/runs/run%2Fwith%20spaces",
    ],
  );
});

test("startRun posts the input and optional idempotency key", async () => {
  const { instance, calls } = client(() => json({ run: { id: "r1" }, deduplicated: false }, 202));

  const result = await instance.startRun("wf 1", { record: { id: 7 } }, "idem-1");

  assert.equal(result.run.id, "r1");
  assert.equal(calls[0].init.method, "POST");
  assert.equal(calls[0].url, "https://agents.example.com/api/v1/workflows/wf%201/runs");
  assert.deepEqual(JSON.parse(String(calls[0].init.body)), {
    input: { record: { id: 7 } },
    idempotency_key: "idem-1",
  });
});

test("decideApproval posts approve/reject with an optional note", async () => {
  const { instance, calls } = client(() => json({ run: { id: "r1" }, approval_status: "approved" }));

  const result = await instance.decideApproval("r1", "a1", "approve", "looks good");

  assert.equal(result.approval_status, "approved");
  assert.equal(calls[0].url, "https://agents.example.com/api/v1/runs/r1/approvals/a1");
  assert.deepEqual(JSON.parse(String(calls[0].init.body)), { decision: "approve", note: "looks good" });
});

test("HTTP failures surface as LayerFlowError with code and details", async () => {
  const { instance } = client(() =>
    json({ error: { code: "workflow_run_quota_exceeded", message: "Daily workflow run limit reached", details: { limit: 10 } } }, 429),
  );

  await assert.rejects(instance.startRun("w1", {}), (error: unknown) => {
    assert.ok(error instanceof LayerFlowError);
    assert.equal(error.status, 429);
    assert.equal(error.code, "workflow_run_quota_exceeded");
    assert.equal(error.message, "Daily workflow run limit reached");
    assert.deepEqual(error.details, { limit: 10 });
    return true;
  });
});

test("MCP helpers return results and expose JSON-RPC errors", async () => {
  const { instance, calls } = client((call) => {
    const payload = JSON.parse(String(call.init.body));
    if (payload.method === "tools/list") {
      return json({ jsonrpc: "2.0", id: payload.id, result: { tools: [{ name: "list_runs", description: "Runs", inputSchema: {} }] } });
    }
    return json({ jsonrpc: "2.0", id: payload.id, error: { code: -32601, message: "Unknown tool 'nope'" } });
  });

  const tools = await instance.mcpListTools();
  assert.equal(tools.tools[0].name, "list_runs");
  assert.equal(calls[0].url, "https://agents.example.com/api/v1/mcp");
  assert.deepEqual(JSON.parse(String(calls[0].init.body)), {
    jsonrpc: "2.0",
    id: "sdk-1",
    method: "tools/list",
    params: {},
  });

  await assert.rejects(instance.mcpCallTool("nope"), (error: unknown) => {
    assert.ok(error instanceof LayerFlowError);
    assert.equal(error.status, 200);
    assert.equal(error.code, "mcp_-32601");
    return true;
  });
  assert.deepEqual(JSON.parse(String(calls[1].init.body)), {
    jsonrpc: "2.0",
    id: "sdk-2",
    method: "tools/call",
    params: { name: "nope", arguments: {} },
  });
});

test("non-JSON error bodies fall back to a generic http_error", async () => {
  const { instance } = client(() => new Response("bad gateway", { status: 502 }));

  await assert.rejects(instance.listWorkflows(), (error: unknown) => {
    assert.ok(error instanceof LayerFlowError);
    assert.equal(error.status, 502);
    assert.equal(error.code, "http_error");
    return true;
  });
});
