// Viewmodel of the metrics dashboard of a run (UI §12.1, §12.2; F-21.07).
//
// The UI §12.1 figures come from the F-09.05 run metrics of `GET /runs/{run_id}`. The quality
// metrics of UI §12.2 that one run's events can carry are folded here. Formal Success is a status,
// never a percentage. Solvability and value estimates are model or heuristic estimates and are
// labelled as such. Pass@k needs several samples at one budget and is a benchmark metric, so the
// dashboard points there instead of computing it from one run.

import type { EventEnvelope, RunMetrics } from "./api";

/** Formal Success of UI §12.2: proven only with a verified proof event behind it. */
export type FormalSuccess = "PROVEN" | "NOT_PROVEN";

export function formalSuccess(m: RunMetrics): FormalSuccess {
  return m.verified_proofs > 0 ? "PROVEN" : "NOT_PROVEN";
}

/** Failed checks per check, or `null` before the first check. */
export function solverErrorRate(m: RunMetrics): number | null {
  const checks = m.checks ?? 0;
  return checks === 0 ? null : (m.failed_checks ?? 0) / checks;
}

/** Cost per formally verified proof; `null` without a proof or without a measured cost. */
export function costPerProof(m: RunMetrics): number | null {
  if (m.verified_proofs === 0 || m.cost == null) return null;
  return m.cost / m.verified_proofs;
}

/** One point of the value estimate series; always an estimate, never evidence. */
export interface EstimatePoint {
  readonly sequence: number;
  readonly value: number;
  /** Proof node of a `proof.node.assessed`, or `null` for an attempt's own estimate. */
  readonly nodeId: string | null;
  readonly source: string;
  readonly basis: "MODEL_ESTIMATE" | "HEURISTIC" | "ATTEMPT";
}

function str(payload: Record<string, unknown>, key: string): string | null {
  const v = payload[key];
  return typeof v === "string" && v.length > 0 ? v : null;
}

function unit(payload: Record<string, unknown>): number | null {
  const v = payload.estimated_solvability;
  return typeof v === "number" && v >= 0 && v <= 1 ? v : null;
}

/** Value estimates of the run in sequence order: node assessments and attempt estimates. */
export function estimateSeries(
  events: readonly EventEnvelope[],
): EstimatePoint[] {
  const points: EstimatePoint[] = [];
  for (const { type, payload, sequence } of events) {
    const value = unit(payload);
    if (value === null) continue;
    if (type === "proof.node.assessed") {
      const basis = payload.basis;
      if (basis !== "MODEL_ESTIMATE" && basis !== "HEURISTIC") continue;
      points.push({
        sequence,
        value,
        nodeId: str(payload, "proof_node_id"),
        source: str(payload, "estimator") ?? "unbekannt",
        basis,
      });
    } else if (type === "proof.attempt.finished") {
      points.push({
        sequence,
        value,
        nodeId: null,
        source: str(payload, "attempt_id") ?? "unbekannt",
        basis: "ATTEMPT",
      });
    }
  }
  return points;
}

/**
 * Proof length: verified steps of the run. Only `proof.step.verified` with a
 * `verification_result_id` counts; the length says nothing about correctness (UI §12.2).
 */
export function verifiedSteps(events: readonly EventEnvelope[]): number {
  const steps = new Set<string>();
  for (const { type, payload } of events) {
    if (type !== "proof.step.verified") continue;
    const step = str(payload, "step_id");
    if (step !== null && str(payload, "verification_result_id") !== null)
      steps.add(step);
  }
  return steps.size;
}
