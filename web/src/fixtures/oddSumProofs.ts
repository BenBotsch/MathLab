// Event sequences of the algebraic and the inductive odd-sum proof (F-08.10) for web tests.
import type { EventEnvelope } from "../api";

export const HASH = "sha256:odd-sum";
export const ALGEBRA = "proof.algebra.manipulation";
export const INDUCTION = "proof.induction.natural_numbers";
export const ALGEBRAIC =
  "by\n  have h := Finset.sum_range_id_mul_two n\n  nlinarith";
export const BASE = "by simp";
export const STEP = "by\n  rw [Finset.sum_range_succ, ih]\n  ring";

export function run(
  runId: string,
  rows: [string, Record<string, unknown>, string?][],
  hash = HASH,
): EventEnvelope[] {
  const all: [string, Record<string, unknown>, string?][] = [
    [
      "run.created",
      { statement_hash: hash, natural_statement: "∑(2k−1) = n²" },
    ],
    ...rows,
  ];
  return all.map(([type, payload, node], i) => ({
    event_id: `${runId}-${i}`,
    sequence: i + 1,
    timestamp: "2026-12-07T12:00:00Z",
    type,
    schema_version: 1,
    run_id: runId,
    trace_id: "t",
    payload,
    proof_node_id: node ?? null,
  }));
}

export const algebraic = run("run-a", [
  ["strategy.selected", { method: ALGEBRA }],
  ["proof.step.proposed", { step_id: "a0", tactic: "by ring" }, "root"],
  ["proof.step.rejected", { step_id: "a0", message: "ring failed" }],
  ["proof.step.proposed", { step_id: "a1", tactic: ALGEBRAIC }, "root"],
  ["proof.step.verified", { step_id: "a1", verification_result_id: "r1" }],
]);

export const inductive = run("run-i", [
  ["strategy.selected", { method: INDUCTION }],
  ["lemma.discovered", { lemma_id: "base", name: "base_case" }, "base"],
  ["lemma.discovered", { lemma_id: "step", name: "induction_step" }, "step"],
  ["proof.step.proposed", { step_id: "b", tactic: BASE }, "base"],
  ["lemma.verified", { lemma_id: "base", verification_result_id: "r2" }],
  ["proof.step.verified", { step_id: "b", verification_result_id: "r2" }],
  ["proof.step.proposed", { step_id: "s", tactic: STEP }, "step"],
  ["lemma.verified", { lemma_id: "step", verification_result_id: "r3" }],
  ["proof.step.verified", { step_id: "s", verification_result_id: "r3" }],
]);
