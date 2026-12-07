import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import {
  ProofComparison,
  ProofComparisonView,
} from "./components/ProofComparison";
import { comparisonProblem, proofRoute } from "./proofComparison";

afterEach(cleanup);

const HASH = "sha256:odd-sum";
const ALGEBRA = "proof.algebra.manipulation";
const INDUCTION = "proof.induction.natural_numbers";
const ALGEBRAIC = "by\n  have h := Finset.sum_range_id_mul_two n\n  nlinarith";
const BASE = "by simp";
const STEP = "by\n  rw [Finset.sum_range_succ, ih]\n  ring";

function run(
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

const algebraic = run("run-a", [
  ["strategy.selected", { method: ALGEBRA }],
  ["proof.step.proposed", { step_id: "a0", tactic: "by ring" }, "root"],
  ["proof.step.rejected", { step_id: "a0", message: "ring failed" }],
  ["proof.step.proposed", { step_id: "a1", tactic: ALGEBRAIC }, "root"],
  ["proof.step.verified", { step_id: "a1", verification_result_id: "r1" }],
]);

const inductive = run("run-i", [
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

describe("proofRoute", () => {
  it("rebuilds the algebraic route with its rejected attempt", () => {
    const route = proofRoute("run-a", algebraic);
    expect(route.methods).toEqual([ALGEBRA]);
    expect(route.statementHash).toBe(HASH);
    expect(route.steps.map((s) => s.status)).toEqual(["REJECTED", "VERIFIED"]);
    expect(route.verified).toBe(true);
  });

  it("verifies an induction only when every part is verified", () => {
    const route = proofRoute("run-i", inductive);
    expect(route.steps.map((s) => s.lemma)).toEqual([
      "base_case",
      "induction_step",
    ]);
    expect([route.lemmas, route.verifiedLemmas, route.verified]).toEqual([
      2,
      2,
      true,
    ]);
    const half = proofRoute("run-i", inductive.slice(0, 7));
    expect([half.verifiedLemmas, half.verified]).toEqual([1, false]);
  });

  it("never treats a verified claim without checker result as verified", () => {
    const claim = run("run-x", [
      ["proof.step.proposed", { step_id: "x", tactic: "by trivial" }, "root"],
      ["proof.step.verified", { step_id: "x" }],
      ["lemma.discovered", { lemma_id: "l", name: "l" }, "l"],
      ["lemma.verified", { lemma_id: "l" }],
    ]);
    const route = proofRoute("run-x", claim);
    expect(route.steps[0]?.status).toBe("OPEN");
    expect(route.verified).toBe(false);
  });
});

describe("comparisonProblem", () => {
  it("compares only several runs with the same statement", () => {
    const a = proofRoute("run-a", algebraic);
    expect(comparisonProblem([a])).toMatch(/mindestens zwei/);
    expect(comparisonProblem([a, proofRoute("run-i", inductive)])).toBeNull();
    const other = proofRoute("run-o", run("run-o", [], "sha256:other"));
    expect(comparisonProblem([a, other])).toMatch(/verschiedene Zielaussagen/);
    expect(comparisonProblem([a, proofRoute("run-n", [])])).toMatch(
      /keine Zielaussage/,
    );
  });
});

describe("ProofComparisonView", () => {
  it("shows the algebraic and the inductive odd-sum proof side by side", () => {
    render(
      <ProofComparisonView
        routes={[
          proofRoute("run-a", algebraic),
          proofRoute("run-i", inductive),
        ]}
      />,
    );
    const columns = screen.getAllByRole("article");
    expect(columns).toHaveLength(2);
    const [a, i] = columns as [HTMLElement, HTMLElement];
    expect(within(a).getByRole("heading", { name: ALGEBRA })).toBeTruthy();
    expect(within(i).getByRole("heading", { name: INDUCTION })).toBeTruthy();
    expect(within(a).getByText(/Formal geprüfter Beweis/)).toBeTruthy();
    expect(within(i).getByText(/2 von 2 Teilzielen geprüft/)).toBeTruthy();
    expect(within(i).getByText("base_case")).toBeTruthy();
    expect(screen.getByText(/keine Wahrheitskriterien/)).toBeTruthy();
  });

  it("does not set routes of different statements side by side", () => {
    render(
      <ProofComparisonView
        routes={[
          proofRoute("run-a", algebraic),
          proofRoute("run-o", run("run-o", [], "sha256:other")),
        ]}
      />,
    );
    expect(screen.queryAllByRole("article")).toHaveLength(0);
    expect(screen.getByRole("status").textContent).toMatch(/verschiedene/);
  });
});

describe("ProofComparison", () => {
  it("loads the events of each run from the API", async () => {
    const byRun: Record<string, EventEnvelope[]> = {
      "run-a": algebraic,
      "run-i": inductive,
    };
    const fetchFn = (async (url: string) => {
      const match = /runs\/([^/]+)\/events\?after=(\d+)/.exec(url);
      const events = match ? (byRun[match[1] ?? ""] ?? []) : [];
      const page = Number(match?.[2] ?? 0) === 0 ? events : [];
      return new Response(JSON.stringify(page), { status: 200 });
    }) as typeof fetch;
    render(<ProofComparison runIds={["run-a", "run-i"]} fetchFn={fetchFn} />);
    expect(await screen.findAllByRole("article")).toHaveLength(2);
  });
});
