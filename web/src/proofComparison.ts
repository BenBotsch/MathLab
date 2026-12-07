// Side-by-side comparison of alternative proofs of the same target (UI §4.4 "Vergleich"; F-16.08).
//
// Each alternative proof lives in a run of its own (F-08.10, mode `ALTERNATIVE_PROOF`). A column
// is rebuilt from that run's events only: the method from `strategy.selected`, the target from
// `run.created` (`statement_hash`) and the steps from `proof.step.proposed`. Whether a step or a
// route counts as verified comes from the checker events alone, never from the client: a step is
// verified through `proof.step.verified` with a `verification_result_id`, a lemma through
// `lemma.verified` with one. A route is verified when its main goal has a verified step, or when
// every discovered lemma is verified (the parts of an induction, as in `verified_route`).
// Runs with another statement hash are not set side by side; they prove something else.

import type { EventEnvelope } from "./api";

export type CheckStatus = "VERIFIED" | "REJECTED" | "OPEN";

export interface RouteStep {
  readonly stepId: string;
  readonly tactic: string;
  readonly lemma: string | null;
  readonly status: CheckStatus;
}

export interface ProofRouteView {
  readonly runId: string;
  readonly statementHash: string | null;
  readonly statement: string | null;
  readonly methods: readonly string[];
  readonly steps: readonly RouteStep[];
  readonly lemmas: number;
  readonly verifiedLemmas: number;
  readonly verified: boolean;
}

function text(payload: Record<string, unknown>, key: string): string | null {
  const value = payload[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** The proof route of one run, rebuilt from its events in sequence order. */
export function proofRoute(
  runId: string,
  events: readonly EventEnvelope[],
): ProofRouteView {
  let statementHash: string | null = null;
  let statement: string | null = null;
  const methods: string[] = [];
  const lemmaNames = new Map<string, string>();
  const verifiedLemmas = new Set<string>();
  const proposed = new Map<string, { tactic: string; node: string | null }>();
  const status = new Map<string, CheckStatus>();
  for (const { type, payload, proof_node_id } of events) {
    if (type === "run.created") {
      statementHash ??= text(payload, "statement_hash");
      statement ??=
        text(payload, "natural_statement") ?? text(payload, "lean_code");
    } else if (type === "strategy.selected") {
      const method = text(payload, "method");
      if (method !== null && !methods.includes(method)) methods.push(method);
    } else if (type === "lemma.discovered") {
      const id = text(payload, "lemma_id");
      if (id !== null && !lemmaNames.has(id))
        lemmaNames.set(id, text(payload, "name") ?? id);
    } else if (type === "lemma.verified") {
      const id = text(payload, "lemma_id");
      if (id !== null && text(payload, "verification_result_id") !== null)
        verifiedLemmas.add(id);
    } else if (type === "proof.step.proposed") {
      const id = text(payload, "step_id");
      const tactic = text(payload, "tactic");
      if (id !== null && tactic !== null && !proposed.has(id))
        proposed.set(id, { tactic, node: proof_node_id ?? null });
    } else if (
      type === "proof.step.verified" ||
      type === "proof.step.rejected"
    ) {
      const id = text(payload, "step_id");
      // The first check result wins; a verified claim needs its checker result.
      if (id === null || status.has(id)) continue;
      if (type === "proof.step.rejected") status.set(id, "REJECTED");
      else if (text(payload, "verification_result_id") !== null)
        status.set(id, "VERIFIED");
    }
  }
  const steps = [...proposed].map(([stepId, { tactic, node }]) => ({
    stepId,
    tactic,
    lemma: node === null ? null : (lemmaNames.get(node) ?? null),
    status: status.get(stepId) ?? "OPEN",
  }));
  const mainVerified = steps.some(
    (s) => s.lemma === null && s.status === "VERIFIED",
  );
  const allLemmas =
    lemmaNames.size > 0 &&
    [...lemmaNames.keys()].every((id) => verifiedLemmas.has(id));
  return {
    runId,
    statementHash,
    statement,
    methods,
    steps,
    lemmas: lemmaNames.size,
    verifiedLemmas: [...lemmaNames.keys()].filter((id) =>
      verifiedLemmas.has(id),
    ).length,
    verified: mainVerified || allLemmas,
  };
}

/** Why the routes cannot be set side by side, or `null` if they can. */
export function comparisonProblem(
  routes: readonly ProofRouteView[],
): string | null {
  if (routes.length < 2)
    return "Für einen Vergleich mindestens zwei Runs wählen.";
  const hashes = new Set(routes.map((r) => r.statementHash));
  if (hashes.has(null))
    return "Ein Run nennt keine Zielaussage (run.created fehlt).";
  if (hashes.size > 1)
    return "Die Runs beweisen verschiedene Zielaussagen und werden nicht verglichen.";
  return null;
}
