// Structured history of one agent execution for the agent inspector (UI §7.3; F-17.09).
//
// Only what the events record is shown: subtasks, tool calls with their parameters and results,
// resources the agent used (context and retrieved lemmas), the result messages it reported (method,
// status, recommended next action) and status changes with their reasons. The UI must not present
// this as a live record of the model's internal reasoning (UI §7.3); there is none in the events.

import type { EventEnvelope } from "./api";

export type HistoryKind = "SUBTASK" | "TOOL" | "TOOL_RESULT" | "STATUS";

export interface HistoryEntry {
  readonly sequence: number;
  readonly timestamp: string;
  readonly kind: HistoryKind;
  readonly text: string;
  /** A failed tool call or a status `FAILED`: shown as technical error. */
  readonly error: boolean;
}

export interface ResultSummary {
  readonly sequence: number;
  readonly status: string | null;
  readonly method: string | null;
  readonly remainingGoals: number | null;
  readonly nextAction: string | null;
  readonly downgraded: readonly string[];
}

export interface AgentHistory {
  readonly entries: readonly HistoryEntry[];
  readonly resources: readonly {
    readonly kind: string;
    readonly reference: string;
  }[];
  readonly results: readonly ResultSummary[];
  /** Status changes after a failure back to `RUNNING`: the retries of this execution. */
  readonly retries: number;
}

function text(
  payload: Record<string, unknown> | null,
  key: string,
): string | null {
  const value = payload?.[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function parameters(payload: Record<string, unknown>): string {
  const params = record(payload["parameters"]);
  if (params === null) return "";
  const parts = Object.entries(params).map(([k, v]) => `${k}=${String(v)}`);
  return parts.length === 0 ? "" : ` (${parts.join(", ")})`;
}

/** History of the execution `executionId` after `events`, in event order. */
export function agentHistory(
  events: readonly EventEnvelope[],
  executionId: string,
): AgentHistory {
  const entries: HistoryEntry[] = [];
  const resources: { kind: string; reference: string }[] = [];
  const results: ResultSummary[] = [];
  let agentId: string | null = null;
  let taskId: string | null = null;
  let failed = false;
  let retries = 0;
  for (const { type, payload, sequence, timestamp } of events) {
    const own = text(payload, "execution_id") === executionId;
    const add = (kind: HistoryKind, value: string, error = false) =>
      entries.push({ sequence, timestamp, kind, text: value, error });
    if (type === "agent.started" && own) {
      agentId = text(payload, "agent_id");
      taskId = text(payload, "task_id");
    } else if (
      type === "agent.started" &&
      taskId !== null &&
      text(payload, "parent_task_id") === taskId
    ) {
      add(
        "SUBTASK",
        `${text(payload, "task_id") ?? "ohne Aufgabe"} an ${text(payload, "agent_id") ?? "?"}`,
      );
    } else if (type === "agent.tool.called" && own) {
      add("TOOL", `${text(payload, "tool") ?? "?"}${parameters(payload)}`);
    } else if (type === "agent.tool.finished" && own) {
      const ok = payload["ok"] === true;
      add(
        "TOOL_RESULT",
        `${text(payload, "tool") ?? "?"} ${ok ? "fertig" : "fehlgeschlagen"}`,
        !ok,
      );
    } else if (type === "agent.status.changed" && own) {
      const status = text(payload, "status") ?? "?";
      const reason = text(payload, "reason");
      if (status === "RUNNING" && failed) retries += 1;
      failed = status === "FAILED";
      add("STATUS", reason === null ? status : `${status}: ${reason}`, failed);
    } else if (type === "resource.used" && own) {
      const kind = text(payload, "kind");
      const reference = text(payload, "reference");
      if (kind !== null && reference !== null)
        resources.push({ kind, reference });
    } else if (type === "agent.result.reported") {
      const message = record(payload["message"]);
      if (
        agentId === null ||
        text(message, "agent") !== agentId ||
        text(message, "task_id") !== taskId
      )
        continue;
      const remaining = message?.["remaining_goals"];
      const downgraded = payload["downgraded_parts"];
      results.push({
        sequence,
        status: text(message, "status"),
        method: text(message, "method"),
        remainingGoals: typeof remaining === "number" ? remaining : null,
        nextAction: text(message, "recommended_next_action"),
        downgraded: Array.isArray(downgraded)
          ? downgraded.filter((d): d is string => typeof d === "string")
          : [],
      });
    }
  }
  return { entries, resources, results, retries };
}
