import type { EventEnvelope } from "./api";
import { describeEvent } from "./timeline";

/** Technical status of an agent execution (`AgentStatus`); says nothing about validity. */
export type AgentStatus =
  | "RUNNING"
  | "FINISHED"
  | "FAILED"
  | "PAUSED"
  | "CANCELLED";

export const AGENT_STATUS_LABEL: Readonly<Record<AgentStatus, string>> = {
  RUNNING: "Läuft",
  FINISHED: "Abgeschlossen",
  FAILED: "Fehlgeschlagen",
  PAUSED: "Pausiert",
  CANCELLED: "Abgebrochen",
};

export interface AgentActivity {
  readonly type: string;
  readonly text: string;
  readonly timestamp: string;
}

/** A tool call of `agent.tool.called`; `ok` is `null` while the call is open. */
export interface ToolCall {
  readonly callId: string;
  readonly tool: string;
  readonly timestamp: string;
  readonly ok: boolean | null;
}

/** One agent execution of a run, folded from its events (F-18.01, F-18.02). */
export interface AgentExecution {
  readonly executionId: string;
  readonly agentId: string;
  readonly agentVersion: string;
  readonly role: string | null;
  readonly taskId: string | null;
  readonly parentTaskId: string | null;
  /** Mathematical goal of the task, if its input names one. */
  readonly goal: string | null;
  /** Step of workflow B the task belongs to: the work phase of UI §5.2. */
  readonly workflowStep: string | null;
  readonly model: string | null;
  readonly inference: Readonly<Record<string, unknown>> | null;
  readonly status: AgentStatus;
  /** Reason of the last status change, e.g. the error of a crash. */
  readonly reason: string | null;
  readonly startedAt: string;
  /** Time of the last status change away from `RUNNING`; `null` while it runs. */
  readonly endedAt: string | null;
  /** Model tokens reported so far; `null` if none were reported. */
  readonly tokensUsed: number | null;
  readonly toolCalls: number;
  readonly lastToolCall: ToolCall | null;
  /** Tools called and not yet returned. */
  readonly openToolCalls: readonly ToolCall[];
  /** Proof nodes this execution created (`proof.goal.created`). */
  readonly goalsCreated: readonly string[];
  /** Of those, the nodes with a step the checker verified, with a verification result. */
  readonly goalsVerified: readonly string[];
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

const count = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) && value >= 0
    ? value
    : null;

const record = (value: unknown): Record<string, unknown> | null =>
  value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;

/**
 * Agent executions of a run from `agent.started` and `agent.status.changed`. Tool events update
 * the calls of their execution; `proof.goal.created` of an agent adds a goal to its latest
 * execution, and a `proof.step.verified` with a verification result marks the step's goal as
 * verified. Every other event with an `agent_id` becomes the last activity of that agent.
 */
export function foldAgents(events: readonly EventEnvelope[]): AgentExecution[] {
  const byExecution = new Map<string, AgentExecution>();
  const latestOfAgent = new Map<string, string>();
  const nodeOfStep = new Map<string, string>();
  const update = (
    id: string | undefined | null,
    patch: (old: AgentExecution) => Partial<AgentExecution>,
  ) => {
    const old = id ? byExecution.get(id) : undefined;
    if (old && id) byExecution.set(id, { ...old, ...patch(old) });
  };
  for (const event of events) {
    const p = event.payload;
    const activity: AgentActivity = {
      type: event.type,
      text: describeEvent(event).text,
      timestamp: event.timestamp,
    };
    const latest = event.agent_id
      ? latestOfAgent.get(event.agent_id)
      : undefined;
    if (event.type === "agent.started") {
      const executionId = text(p.execution_id);
      const agentId = text(p.agent_id);
      if (executionId === null || agentId === null) continue;
      byExecution.set(executionId, {
        executionId,
        agentId,
        agentVersion: text(p.agent_version) ?? "",
        role: text(p.role),
        taskId: text(p.task_id),
        parentTaskId: text(p.parent_task_id),
        goal: text(p.goal),
        workflowStep: text(p.workflow_step),
        model: text(p.model),
        inference: record(p.inference),
        status: "RUNNING",
        reason: null,
        startedAt: event.timestamp,
        endedAt: null,
        tokensUsed: null,
        toolCalls: 0,
        lastToolCall: null,
        openToolCalls: [],
        goalsCreated: [],
        goalsVerified: [],
        lastActivity: activity,
      });
      latestOfAgent.set(agentId, executionId);
    } else if (event.type === "agent.status.changed") {
      const status = STATUSES.find((s) => s === p.status);
      if (status === undefined) continue;
      // The status change keeps the last activity before it, so a crash shows what ran last.
      update(text(p.execution_id), () => ({
        status,
        reason: text(p.reason),
        endedAt: status === "RUNNING" ? null : event.timestamp,
      }));
    } else if (event.type === "agent.tool.called") {
      const callId = text(p.call_id);
      const tool = text(p.tool);
      if (callId === null || tool === null) continue;
      const call: ToolCall = {
        callId,
        tool,
        timestamp: event.timestamp,
        ok: null,
      };
      update(text(p.execution_id), (old) => ({
        toolCalls: old.toolCalls + 1,
        lastToolCall: call,
        openToolCalls: [...old.openToolCalls, call],
        lastActivity: activity,
      }));
    } else if (event.type === "agent.tool.finished") {
      const callId = text(p.call_id);
      if (callId === null) continue;
      const ok = p.ok === true;
      update(text(p.execution_id), (old) => ({
        openToolCalls: old.openToolCalls.filter((c) => c.callId !== callId),
        lastToolCall:
          old.lastToolCall?.callId === callId
            ? { ...old.lastToolCall, ok }
            : old.lastToolCall,
        tokensUsed: count(p.tokens_used) ?? old.tokensUsed,
        lastActivity: activity,
      }));
    } else {
      const node = event.proof_node_id ?? null;
      if (event.type === "proof.goal.created") {
        const created = text(p.proof_node_id);
        if (created !== null)
          update(latest, (old) => ({
            goalsCreated: [...old.goalsCreated, created],
          }));
      } else if (event.type === "proof.step.proposed") {
        const step = text(p.step_id);
        if (step !== null && node !== null) nodeOfStep.set(step, node);
      } else if (event.type === "proof.step.verified") {
        // Verified only with the checker's result (invariant "Kein VERIFIED ohne Prüfnachweis").
        const step = text(p.step_id);
        const verified = step === null ? undefined : nodeOfStep.get(step);
        if (verified !== undefined && text(p.verification_result_id) !== null)
          for (const [id, e] of byExecution)
            if (
              e.goalsCreated.includes(verified) &&
              !e.goalsVerified.includes(verified)
            )
              byExecution.set(id, {
                ...e,
                goalsVerified: [...e.goalsVerified, verified],
              });
      }
      if (event.agent_id) update(latest, () => ({ lastActivity: activity }));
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

/** Run time of `execution` in seconds, up to `now` while it runs; `null` for bad timestamps. */
export function durationSeconds(
  execution: AgentExecution,
  now: number,
): number | null {
  const start = Date.parse(execution.startedAt);
  const end = execution.endedAt === null ? now : Date.parse(execution.endedAt);
  if (Number.isNaN(start) || Number.isNaN(end)) return null;
  return Math.max(0, Math.round((end - start) / 1000));
}

/** Request events after which the orchestrator queues a task for an agent (F-18.07). */
export const QUEUE_REQUESTS: Readonly<Record<string, string>> = {
  "agent.follow_up.requested": "Folgeauftrag",
  "branch.investigation.requested": "Branch-Untersuchung",
  "lemma.recheck.requested": "Lemma-Nachprüfung",
};

/** A queued task: requested, but no `agent.started` names its `task_id` yet. */
export interface QueuedTask {
  readonly runId: string;
  readonly taskId: string;
  readonly agentId: string;
  readonly request: string;
  readonly requestedAt: string;
}

/**
 * Tasks of a run that wait for an agent (F-18.07). The events carry no queue of their own, so a
 * task counts as waiting from its request event until an `agent.started` names its `task_id`.
 */
export function queuedTasks(events: readonly EventEnvelope[]): QueuedTask[] {
  const waiting = new Map<string, QueuedTask>();
  const started = new Set<string>();
  for (const event of events) {
    const p = event.payload;
    const taskId = text(p.task_id);
    if (taskId === null) continue;
    if (event.type === "agent.started") {
      started.add(taskId);
      waiting.delete(taskId);
    } else if (event.type in QUEUE_REQUESTS) {
      const agentId = text(p.agent_id);
      if (agentId === null || waiting.has(taskId) || started.has(taskId))
        continue;
      waiting.set(taskId, {
        runId: event.run_id,
        taskId,
        agentId,
        request: QUEUE_REQUESTS[event.type] ?? event.type,
        requestedAt: event.timestamp,
      });
    }
  }
  return [...waiting.values()];
}

/** Wait time of `task` in seconds up to `now`; `null` for a bad timestamp. */
export function waitSeconds(task: QueuedTask, now: number): number | null {
  const start = Date.parse(task.requestedAt);
  return Number.isNaN(start)
    ? null
    : Math.max(0, Math.round((now - start) / 1000));
}
