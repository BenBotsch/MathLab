// Replay of a stored run at a chosen sequence (UI §9.1, §9.2; F-19.06).
//
// Every view of the workspace folds its state from the run's events. Replaying sequence `n`
// therefore means folding the events up to `n` again: the reconstruction is deterministic and
// every view shows the same point in time. The proof graph status starts from an empty graph
// and takes the same deltas the live view applies (`applyGraphDelta`), so a node is `VERIFIED`
// at `n` only if a step with a verification result was verified up to `n`.

import type { EventEnvelope, ProofGraphResponse } from "./api";
import { foldAgents, type AgentExecution } from "./agents";
import { applyGraphDelta } from "./proofGraph";
import { describeEvent } from "./timeline";
import { modelsOfAgents } from "./timelineFilter";

/** Events up to and including `at`; `null` follows the live run and keeps all events. */
export function eventsUntil(
  events: readonly EventEnvelope[],
  at: number | null,
): readonly EventEnvelope[] {
  return at === null ? events : events.filter((e) => e.sequence <= at);
}

/** Proof graph status of a run after `events`, rebuilt from an empty graph. */
export function replayGraph(
  runId: string,
  events: readonly EventEnvelope[],
): ProofGraphResponse {
  return events.reduce(applyGraphDelta, {
    run_id: runId,
    sequence: 0,
    graph: { attempts: {}, nodes: {}, steps: {} },
  });
}

export interface ReplayEntry {
  readonly sequence: number;
  readonly text: string;
}

/** The run state of UI §9.2 at one sequence. */
export interface ReplayedRun {
  readonly sequence: number;
  /** Timestamp of the event at `sequence`; `null` before the first event. */
  readonly timestamp: string | null;
  readonly agents: readonly AgentExecution[];
  /** Proof nodes not yet verified at this point. */
  readonly openGoals: readonly string[];
  readonly verifiedGoals: readonly string[];
  readonly hypotheses: readonly string[];
  /** Rejected steps and failed verifications so far. */
  readonly failures: readonly ReplayEntry[];
  readonly counterexamples: readonly ReplayEntry[];
  /** Model per agent and the tools called so far. */
  readonly models: Readonly<Record<string, string>>;
  readonly tools: readonly string[];
  /** Last `budget.updated` up to this point; `null` if none. */
  readonly budget: {
    readonly modelCalls: number;
    readonly tokens: number | null;
    readonly runtimeSeconds: number;
  } | null;
}

const num = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;

/** Reconstruct the run state after the events up to `at` (`null`: all events). */
export function reconstruct(
  runId: string,
  events: readonly EventEnvelope[],
  at: number | null,
): ReplayedRun {
  const until = eventsUntil(events, at);
  const last = until.at(-1);
  const nodes = replayGraph(runId, until).graph.nodes ?? {};
  const ids = Object.keys(nodes).sort();
  const entry = (e: EventEnvelope): ReplayEntry => ({
    sequence: e.sequence,
    text: describeEvent(e).text,
  });
  let budget: ReplayedRun["budget"] = null;
  const tools = new Set<string>();
  for (const e of until) {
    if (e.type === "budget.updated")
      budget = {
        modelCalls: num(e.payload.model_calls_used) ?? 0,
        tokens: num(e.payload.tokens_used),
        runtimeSeconds: num(e.payload.runtime_seconds_used) ?? 0,
      };
    if (e.type === "agent.tool.called" && typeof e.payload.tool === "string")
      tools.add(e.payload.tool);
  }
  return {
    sequence: last?.sequence ?? 0,
    timestamp: last?.timestamp ?? null,
    agents: foldAgents(until),
    openGoals: ids.filter((id) => nodes[id]?.status !== "VERIFIED"),
    verifiedGoals: ids.filter((id) => nodes[id]?.status === "VERIFIED"),
    hypotheses: until
      .filter((e) => e.type === "hypothesis.created")
      .map((e) => String(e.payload.statement ?? "")),
    failures: until
      .filter(
        (e) =>
          e.type === "proof.step.rejected" ||
          e.type === "proof.verification.failed",
      )
      .map(entry),
    counterexamples: until
      .filter((e) => e.type === "counterexample.found")
      .map(entry),
    models: Object.fromEntries(modelsOfAgents(until)),
    tools: [...tools].sort(),
    budget,
  };
}
