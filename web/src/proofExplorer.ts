// Proof Explorer (UI §2.1, §13.2; F-21.05): finished and partial proofs of each statement with
// their variants and check status, and a comparison of the proofs of one statement.
//
// Runs are grouped by the `statement_hash` of their `run.created` (`RunDetail.created`), so only
// proofs of the same formal statement are compared. The dimensions of UI §13.2 stay separate and
// are not folded into one score: lemmas used, methods, length, runtime and reusability. Length
// counts only the verified steps that make up the proof; a rejected attempt is not part of it.
// Understandability has no measure yet and is reported as not measured instead of guessed.

import type { RunDetail } from "./api";
import type { ProofRouteView } from "./proofComparison";

export interface StatementGroup {
  readonly statementHash: string;
  readonly statement: string;
  readonly runs: readonly RunDetail[];
}

/** Runs grouped by statement; runs without `created` (older than F-14.18) cannot be grouped. */
export function groupByStatement(runs: readonly RunDetail[]): StatementGroup[] {
  const groups = new Map<string, { statement: string; runs: RunDetail[] }>();
  for (const run of runs) {
    const created = run.created;
    if (!created) continue;
    const group = groups.get(created.statement_hash);
    if (group) group.runs.push(run);
    else
      groups.set(created.statement_hash, {
        statement: created.natural_statement ?? created.title,
        runs: [run],
      });
  }
  return [...groups].map(([statementHash, g]) => ({ statementHash, ...g }));
}

export type ProofState = "FINISHED" | "PARTIAL" | "NONE";

/** Finished means a verified proof; partial means verified lemmas without a proof. */
export function proofState(run: RunDetail): ProofState {
  if (run.run_metrics.verified_proofs > 0) return "FINISHED";
  if (run.run_metrics.verified_lemmas > 0) return "PARTIAL";
  return "NONE";
}

export interface ProofDimensions {
  readonly runId: string;
  readonly verified: boolean;
  readonly methods: readonly string[];
  readonly lemmas: readonly string[];
  readonly tactics: number;
  readonly characters: number;
  readonly runtimeSeconds: number | null;
  readonly verifiedLemmas: number;
}

/** The UI §13.2 dimensions of one route; the runtime comes from the run's budget usage. */
export function dimensions(
  route: ProofRouteView,
  run: RunDetail | undefined,
): ProofDimensions {
  const proof = route.steps.filter((s) => s.status === "VERIFIED");
  return {
    runId: route.runId,
    verified: route.verified,
    methods: route.methods,
    lemmas: proof.flatMap((s) => (s.lemma === null ? [] : [s.lemma])),
    tactics: proof.length,
    characters: proof.reduce(
      (sum, s) => sum + s.tactic.replace(/\s+/g, "").length,
      0,
    ),
    runtimeSeconds: run?.metrics.runtime_seconds_used ?? null,
    verifiedLemmas: route.verifiedLemmas,
  };
}
