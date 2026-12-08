// Tool calls, latencies and cost per agent (UI §12.1, §21 Epic UI-05; F-18.04).
//
// The sums per agent follow `Usage` of `mathlab.run_metrics` exactly, so the agent list and the
// run metrics of F-09.05 show the same numbers: calls and tokens from `usage.recorded`, a model
// call (`model.complete`) without token count counts as a call without token count, a call
// without a model such as `lean.verify` (F-09.08) is no model call, cost, CPU and GPU seconds stay `null` until a
// call reports them, and the memory peak is the maximum. `web/src/fixtures/agent-usage.json` is
// checked against the server by `tests/test_agent_usage_fixture.py`.
//
// Tool calls pair `agent.tool.called` with `agent.tool.finished` of the same call id. The latency
// is the time between both events. A call of the same tool after a failed call in the same
// execution counts as a retry. The events record no cost per tool call; cost is per agent.

import type { EventEnvelope } from "./api";

export interface AgentUsage {
  readonly calls: number;
  readonly model_calls: number;
  readonly tokens: number;
  readonly calls_without_token_count: number;
  readonly cost: number | null;
  readonly cpu_seconds: number | null;
  readonly gpu_seconds: number | null;
  readonly peak_memory_bytes: number | null;
}

export interface ToolCallRow {
  readonly callId: string;
  readonly agentId: string;
  readonly tool: string;
  /** Model of the execution that made the call, from `agent.started`. */
  readonly model: string | null;
  /** `null` while the call is open or a timestamp is unreadable. */
  readonly latencyMs: number | null;
  readonly status: "OPEN" | "OK" | "FAILED";
  readonly tokens: number | null;
  /** The call repeats a failed call of the same tool in the same execution. */
  readonly retry: boolean;
}

export interface AgentUsageRow {
  readonly agentId: string;
  readonly usage: AgentUsage;
  readonly toolCalls: readonly ToolCallRow[];
  readonly retries: number;
}

const EMPTY: AgentUsage = {
  calls: 0,
  model_calls: 0,
  tokens: 0,
  calls_without_token_count: 0,
  cost: null,
  cpu_seconds: null,
  gpu_seconds: null,
  peak_memory_bytes: null,
};

function text(payload: Record<string, unknown>, key: string): string | null {
  const value = payload[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

function num(payload: Record<string, unknown>, key: string): number | null {
  const value = payload[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

const sum = (a: number | null, b: number | null) =>
  a === null ? b : b === null ? a : a + b;
const max = (a: number | null, b: number | null) =>
  a === null ? b : b === null ? a : Math.max(a, b);

/** `usage` plus one `usage.recorded` payload, as `Usage.add` on the server. */
function add(usage: AgentUsage, p: Record<string, unknown>): AgentUsage {
  const input = num(p, "input_tokens");
  const output = num(p, "output_tokens");
  const model = text(p, "operation") === "model.complete" ? 1 : 0;
  return {
    calls: usage.calls + 1,
    model_calls: usage.model_calls + model,
    tokens: usage.tokens + (input ?? 0) + (output ?? 0),
    calls_without_token_count:
      usage.calls_without_token_count +
      (model === 1 && input === null && output === null ? 1 : 0),
    cost: sum(usage.cost, num(p, "cost")),
    cpu_seconds: sum(usage.cpu_seconds, num(p, "cpu_seconds")),
    gpu_seconds: sum(usage.gpu_seconds, num(p, "gpu_seconds")),
    peak_memory_bytes: max(
      usage.peak_memory_bytes,
      num(p, "peak_memory_bytes"),
    ),
  };
}

/** Usage and tool calls per agent after `events`, agents sorted by id as in the run metrics. */
export function agentUsage(events: readonly EventEnvelope[]): AgentUsageRow[] {
  const usage = new Map<string, AgentUsage>();
  const models = new Map<string, string | null>();
  const calls = new Map<
    string,
    ToolCallRow & { readonly execution: string; readonly started: number }
  >();
  const order: string[] = [];
  const ensure = (agent: string) => {
    if (!usage.has(agent)) usage.set(agent, EMPTY);
  };
  for (const { type, payload, timestamp } of events) {
    const agent = text(payload, "agent_id");
    if (agent === null) continue;
    if (type === "agent.started") {
      ensure(agent);
      const execution = text(payload, "execution_id");
      if (execution !== null && !models.has(execution))
        models.set(execution, text(payload, "model"));
    } else if (type === "usage.recorded") {
      usage.set(agent, add(usage.get(agent) ?? EMPTY, payload));
    } else if (type === "agent.tool.called") {
      const callId = text(payload, "call_id");
      const tool = text(payload, "tool");
      const execution = text(payload, "execution_id") ?? "";
      if (callId === null || tool === null || calls.has(callId)) continue;
      ensure(agent);
      const retry = [...calls.values()].some(
        (c) =>
          c.execution === execution && c.tool === tool && c.status === "FAILED",
      );
      calls.set(callId, {
        callId,
        agentId: agent,
        tool,
        model: models.get(execution) ?? null,
        latencyMs: null,
        status: "OPEN",
        tokens: null,
        retry,
        execution,
        started: Date.parse(timestamp),
      });
      order.push(callId);
    } else if (type === "agent.tool.finished") {
      const callId = text(payload, "call_id");
      const call = callId === null ? undefined : calls.get(callId);
      if (!call || call.status !== "OPEN") continue;
      const latency = Date.parse(timestamp) - call.started;
      calls.set(callId!, {
        ...call,
        latencyMs: Number.isFinite(latency) ? latency : null,
        status: payload["ok"] === true ? "OK" : "FAILED",
        tokens: num(payload, "tokens_used"),
      });
    }
  }
  return [...usage.keys()].sort().map((agentId) => {
    const toolCalls = order
      .map((id) => calls.get(id)!)
      .filter((c) => c.agentId === agentId)
      .map(({ execution: _e, started: _s, ...row }) => row);
    return {
      agentId,
      usage: usage.get(agentId)!,
      toolCalls,
      retries: toolCalls.filter((c) => c.retry).length,
    };
  });
}
