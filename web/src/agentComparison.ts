// Comparison of agents or agent profiles by success, cost and failure classes at the same
// budget (UI §20 stage 2; F-18.08).
//
// An agent profile is the agent id with its version, taken from `agent.started`. Its entry in a
// run counts what the events of that run attribute to it: proof nodes it created and the ones
// the checker verified (success), model usage and cost (`usage.recorded`, F-18.04) and rejected
// steps by failure class. The budget of an entry is that of its run: `run.created` with every
// run-wide `budget.updated` limit applied, as the server computes the current limits. Entries
// compare only at an equal, known budget; otherwise the comparison says so and ranks nothing.

import { agentUsage } from "./agentUsage";
import type { EventEnvelope } from "./api";
import { foldAgents } from "./agents";

/** Run-wide limits; `tokens` is `null` without a token limit. */
export interface Budget {
  readonly modelCalls: number;
  readonly tokens: number | null;
  readonly runtimeSeconds: number;
}

export interface ProfileEntry {
  readonly key: string;
  readonly runId: string;
  readonly agentId: string;
  readonly agentVersion: string;
  /** `null` if the run has no `run.created`. */
  readonly budget: Budget | null;
  readonly executions: number;
  readonly goalsCreated: number;
  readonly goalsVerified: number;
  /** Verified share of the created goals; `null` without a created goal. */
  readonly successRate: number | null;
  readonly tokens: number;
  /** `null` until a call reports a cost, which is not 0. */
  readonly cost: number | null;
  /** Rejected steps per failure class; unclassified ones count as `UNCLASSIFIED`. */
  readonly failures: Readonly<Record<string, number>>;
}

export type Comparability =
  | { readonly comparable: true; readonly budget: Budget }
  | { readonly comparable: false; readonly reason: string };

function int(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** Limits of `run.created` with the run-wide budget changes applied; `null` without it. */
export function runBudget(events: readonly EventEnvelope[]): Budget | null {
  let limits: { calls: number; tokens: number | null; runtime: number } | null =
    null;
  for (const { type, payload } of events) {
    if (type === "run.created") {
      const calls = int(payload["max_model_calls"]);
      const runtime = int(payload["max_runtime_seconds"]);
      if (calls === null || runtime === null) continue;
      limits = { calls, tokens: int(payload["max_tokens"]), runtime };
    } else if (
      type === "budget.updated" &&
      limits !== null &&
      (payload["branch_id"] ?? null) === null
    ) {
      const changed = payload["limits"];
      if (typeof changed !== "object" || changed === null) continue;
      const c = changed as Record<string, unknown>;
      limits = {
        calls: int(c["max_model_calls"]) ?? limits.calls,
        tokens: "max_tokens" in c ? int(c["max_tokens"]) : limits.tokens,
        runtime: int(c["max_runtime_seconds"]) ?? limits.runtime,
      };
    }
  }
  return limits === null
    ? null
    : {
        modelCalls: limits.calls,
        tokens: limits.tokens,
        runtimeSeconds: limits.runtime,
      };
}

/** One entry per agent profile of a run, sorted by agent id and version. */
export function profileEntries(
  runId: string,
  events: readonly EventEnvelope[],
): ProfileEntry[] {
  const budget = runBudget(events);
  const usage = new Map(agentUsage(events).map((r) => [r.agentId, r.usage]));
  const failures = new Map<string, Record<string, number>>();
  for (const e of events) {
    if (e.type !== "proof.step.rejected" || !e.agent_id) continue;
    const code = e.payload["failure_code"];
    const key =
      typeof code === "string" && code.length > 0 ? code : "UNCLASSIFIED";
    const counts = failures.get(e.agent_id) ?? {};
    counts[key] = (counts[key] ?? 0) + 1;
    failures.set(e.agent_id, counts);
  }
  const groups = new Map<string, ProfileEntry>();
  for (const x of foldAgents(events)) {
    const key = `${runId}/${x.agentId}@${x.agentVersion}`;
    const prev = groups.get(key);
    const created = (prev?.goalsCreated ?? 0) + x.goalsCreated.length;
    const verified = (prev?.goalsVerified ?? 0) + x.goalsVerified.length;
    groups.set(key, {
      key,
      runId,
      agentId: x.agentId,
      agentVersion: x.agentVersion,
      budget,
      executions: (prev?.executions ?? 0) + 1,
      goalsCreated: created,
      goalsVerified: verified,
      successRate: created === 0 ? null : verified / created,
      // Usage and failures are per agent id, so a second version of the same agent shares them.
      tokens: usage.get(x.agentId)?.tokens ?? 0,
      cost: usage.get(x.agentId)?.cost ?? null,
      failures: failures.get(x.agentId) ?? {},
    });
  }
  return [...groups.values()].sort((a, b) => a.key.localeCompare(b.key));
}

const same = (a: Budget, b: Budget) =>
  a.modelCalls === b.modelCalls &&
  a.tokens === b.tokens &&
  a.runtimeSeconds === b.runtimeSeconds;

/** Whether the entries ran under one known budget; a comparison needs at least two. */
export function comparability(entries: readonly ProfileEntry[]): Comparability {
  if (entries.length < 2)
    return { comparable: false, reason: "Mindestens zwei Einträge wählen." };
  const budgets = entries.map((e) => e.budget);
  const first = budgets[0];
  if (first === null || first === undefined || budgets.includes(null))
    return {
      comparable: false,
      reason: "Das Budget eines Runs ist nicht erfasst.",
    };
  if (!budgets.every((b) => b !== null && same(first, b)))
    return {
      comparable: false,
      reason: "Die Budgets der Runs sind verschieden.",
    };
  return { comparable: true, budget: first };
}
