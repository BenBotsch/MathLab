// Agent, versions, resources and retries of a proof node (UI §7.1 points 7 and 8; F-17.06).
//
// The node's step names its attempt (`attempt_id` of `proof.step.proposed`). Agent, model and tool
// versions come from `proof.attempt.started`, consumption and local retries from
// `proof.attempt.finished` of that attempt: the stored ProofAttempt. Values the events do not carry
// stay `null` and are shown as "not recorded", never as 0 (ADR-0003).

import type { EventEnvelope } from "./api";
import { stepOf } from "./verification";

export interface AttemptInfo {
  readonly attemptId: string;
  readonly agentId: string | null;
  readonly agentVersion: string | null;
  readonly strategyId: string | null;
  /**
   * `strategy_parameters` of the attempt (F-17.11); `null` if the start event is missing or does
   * not carry them, `{}` if the attempt recorded that it used none.
   */
  readonly strategyParameters: Readonly<Record<string, unknown>> | null;
  readonly model: string | null;
  readonly modelVersion: string | null;
  readonly promptVersion: string | null;
  /** Tool versions of the environment, e.g. `["Lean", "4.9.0"]`; a `null` version is unknown. */
  readonly tools: readonly (readonly [string, string | null])[];
  /** `null` while the attempt has not finished. */
  readonly finished: {
    readonly durationMs: number | null;
    readonly modelCalls: number | null;
    readonly inputTokens: number | null;
    readonly outputTokens: number | null;
    readonly peakMemoryBytes: number | null;
    readonly retries: number | null;
    readonly stopReason: string | null;
  } | null;
}

function text(payload: Record<string, unknown>, key: string): string | null {
  const value = payload[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

function count(payload: Record<string, unknown>, key: string): number | null {
  const value = payload[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function object(
  payload: Record<string, unknown> | null,
  key: string,
): Record<string, unknown> | null {
  const value = payload?.[key];
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function tools(environment: Record<string, unknown> | null) {
  const found: [string, string | null][] = [];
  if (environment === null) return found;
  if ("lean" in environment) found.push(["Lean", text(environment, "lean")]);
  if ("mathlib" in environment)
    found.push(["Mathlib", text(environment, "mathlib")]);
  const solvers = object(environment, "solvers");
  for (const name of Object.keys(solvers ?? {}).sort())
    found.push([name, text(solvers!, name)]);
  return found;
}

/** The attempt behind the step of `nodeId` after `events`, or `null` if none is known. */
export function attemptInfo(
  events: readonly EventEnvelope[],
  nodeId: string,
): AttemptInfo | null {
  const stepId = stepOf(events, nodeId);
  if (stepId === null) return null;
  let attemptId: string | null = null;
  for (const { type, payload } of events)
    if (type === "proof.step.proposed" && text(payload, "step_id") === stepId) {
      attemptId = text(payload, "attempt_id");
      break;
    }
  if (attemptId === null) return null;
  const started = events.find(
    (e) =>
      e.type === "proof.attempt.started" &&
      text(e.payload, "attempt_id") === attemptId,
  )?.payload;
  const finished = events.find(
    (e) =>
      e.type === "proof.attempt.finished" &&
      text(e.payload, "attempt_id") === attemptId,
  )?.payload;
  const setup = object(started ?? null, "setup");
  const model = object(setup, "model");
  return {
    attemptId,
    agentId: started ? text(started, "agent_id") : null,
    agentVersion: started ? text(started, "agent_version") : null,
    strategyId: started ? text(started, "strategy_id") : null,
    strategyParameters: object(started ?? null, "strategy_parameters"),
    model: model ? text(model, "name") : null,
    modelVersion: model ? text(model, "version") : null,
    promptVersion: model ? text(model, "prompt_version") : null,
    tools: tools(object(setup, "environment")),
    finished: finished
      ? {
          durationMs: count(finished, "duration_ms"),
          modelCalls: count(finished, "model_calls"),
          inputTokens: count(finished, "input_tokens"),
          outputTokens: count(finished, "output_tokens"),
          peakMemoryBytes: count(finished, "peak_memory_bytes"),
          retries: count(finished, "retries"),
          stopReason: text(finished, "stop_reason"),
        }
      : null,
  };
}
