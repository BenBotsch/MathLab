import type { EventEnvelope } from "./api";
import { describeEvent } from "./timeline";

/** Technical status of an agent execution (`AgentStatus`); says nothing about validity. */
export type AgentStatus =
  | "RUNNING"
  | "FINISHED"
  | "FAILED"
  | "PAUSED"
  | "CANCELLED";

export interface AgentActivity {
  readonly type: string;
  readonly text: string;
  readonly timestamp: string;
}

/** One agent execution of a run, folded from its events (F-18.01). */
export interface AgentExecution {
  readonly executionId: string;
  readonly agentId: string;
  readonly agentVersion: string;
  readonly taskId: string | null;
  readonly parentTaskId: string | null;
  readonly status: AgentStatus;
  /** Reason of the last status change, e.g. the error of a crash. */
  readonly reason: string | null;
  /** Last event of this agent; kept after a crash (UI §18.2). */
  readonly lastActivity: AgentActivity | null;
}

/** An execution with its depth in the task hierarchy, in tree order. */
export interface AgentRow {
  readonly execution: AgentExecution;
  readonly depth: number;
}

const STATUSES: readonly AgentStatus[] = [
  "RUNNING",
  "FINISHED",
  "FAILED",
  "PAUSED",
  "CANCELLED",
];

const text = (value: unknown): string | null =>
  typeof value === "string" && value !== "" ? value : null;

/**
 * Agent executions of a run from `agent.started` and `agent.status.changed`. Every other event
 * with an `agent_id` becomes the last activity of that agent's latest execution.
 */
export function foldAgents(events: readonly EventEnvelope[]): AgentExecution[] {
  const byExecution = new Map<string, AgentExecution>();
  const latestOfAgent = new Map<string, string>();
  const update = (id: string, patch: Partial<AgentExecution>) => {
    const old = byExecution.get(id);
    if (old) byExecution.set(id, { ...old, ...patch });
  };
  for (const event of events) {
    const p = event.payload;
    const activity: AgentActivity = {
      type: event.type,
      text: describeEvent(event).text,
      timestamp: event.timestamp,
    };
    if (event.type === "agent.started") {
      const executionId = text(p.execution_id);
      const agentId = text(p.agent_id);
      if (executionId === null || agentId === null) continue;
      byExecution.set(executionId, {
        executionId,
        agentId,
        agentVersion: text(p.agent_version) ?? "",
        taskId: text(p.task_id),
        parentTaskId: text(p.parent_task_id),
        status: "RUNNING",
        reason: null,
        lastActivity: activity,
      });
      latestOfAgent.set(agentId, executionId);
    } else if (event.type === "agent.status.changed") {
      const executionId = text(p.execution_id);
      const status = STATUSES.find((s) => s === p.status);
      if (executionId === null || status === undefined) continue;
      // The status change keeps the last activity before it, so a crash shows what ran last.
      update(executionId, { status, reason: text(p.reason) });
    } else if (event.agent_id) {
      const executionId = latestOfAgent.get(event.agent_id);
      if (executionId !== undefined)
        update(executionId, { lastActivity: activity });
    }
  }
  return [...byExecution.values()];
}

/**
 * Tree order of the executions: children follow their parent, whose `taskId` they name as
 * `parentTaskId`. Executions with an unknown parent are roots.
 */
export function agentTree(executions: readonly AgentExecution[]): AgentRow[] {
  const tasks = new Set(executions.map((e) => e.taskId).filter((t) => t));
  const children = new Map<string | null, AgentExecution[]>();
  for (const e of executions) {
    const parent =
      e.parentTaskId !== null && tasks.has(e.parentTaskId)
        ? e.parentTaskId
        : null;
    children.set(parent, [...(children.get(parent) ?? []), e]);
  }
  const rows: AgentRow[] = [];
  const seen = new Set<string>();
  const visit = (parent: string | null, depth: number) => {
    for (const e of children.get(parent) ?? []) {
      if (seen.has(e.executionId)) continue;
      seen.add(e.executionId);
      rows.push({ execution: e, depth });
      if (e.taskId !== null) visit(e.taskId, depth + 1);
    }
  };
  visit(null, 0);
  return rows;
}
