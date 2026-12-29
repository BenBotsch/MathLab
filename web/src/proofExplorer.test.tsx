import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import type { EventEnvelope, RunDetail } from "./api";
import { App } from "./App";
import { DimensionTable, ProofExplorer } from "./components/ProofExplorer";
import {
  ALGEBRA,
  ALGEBRAIC,
  algebraic,
  BASE,
  HASH,
  INDUCTION,
  inductive,
  STEP,
} from "./fixtures/oddSumProofs";
import { proofRoute } from "./proofComparison";
import { dimensions, groupByStatement, proofState } from "./proofExplorer";
import { metricsView, runMetrics } from "./apiFixtures";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

afterEach(cleanup);

function detail(
  runId: string,
  hash: string | null,
  proofs = 0,
  lemmas = 0,
  runtime = 7,
): RunDetail {
  return {
    run_id: runId,
    status: "COMPLETED",
    last_sequence: 1,
    metrics: metricsView({
      model_calls_used: 0,
      tokens_used: 0,
      runtime_seconds_used: runtime,
    }),
    run_metrics: runMetrics({
      agents_active: 0,
      agents_completed: 1,
      proof_attempts: 1,
      search_branches: 1,
      verified_lemmas: lemmas,
      verified_proofs: proofs,
      open_obligations: 0,
      tokens_used: 0,
      attempts_without_token_count: 0,
    }),
    created:
      hash === null
        ? null
        : {
            problem_id: "p",
            title: "Odd sum",
            mode: "ALTERNATIVE_PROOF",
            max_model_calls: 1,
            max_runtime_seconds: 60,
            natural_statement: hash === HASH ? "∑(2k−1) = n²" : null,
            statement_id: "s",
            statement_hash: hash,
            lean_code: "theorem t : True := trivial",
          },
    state_version: 1,
  };
}

const RUNS = [
  detail("run-a", HASH, 1, 0, 3),
  detail("run-i", HASH, 0, 2, 5),
  detail("run-o", "sha256:other"),
  detail("run-old", null),
];

const EVENTS: Record<string, EventEnvelope[]> = {
  "run-a": algebraic,
  "run-i": inductive,
};

const fetchFn = (async (input: string) => {
  const url = String(input);
  const events = /runs\/([^/]+)\/events\?after=(\d+)/.exec(url);
  if (events) {
    const all = EVENTS[events[1] ?? ""] ?? [];
    return Response.json(Number(events[2]) === 0 ? all : []);
  }
  const one = /runs\/([^/?]+)$/.exec(url);
  if (one) return Response.json(RUNS.find((r) => r.run_id === one[1]));
  return Response.json({
    runs: RUNS.map(({ run_id, status, last_sequence }) => ({
      run_id,
      status,
      last_sequence,
    })),
  });
}) as typeof fetch;

beforeAll(() => loadViews("#/active-runs", "#/proof-explorer"), LOAD_HOOK_MS);

describe("proof explorer model", () => {
  it("groups runs by statement and skips runs without a target", () => {
    const groups = groupByStatement(RUNS);
    expect(groups.map((g) => g.runs.map((r) => r.run_id))).toEqual([
      ["run-a", "run-i"],
      ["run-o"],
    ]);
    expect(groups[0]?.statement).toBe("∑(2k−1) = n²");
  });

  it("tells finished, partial and empty proofs apart", () => {
    expect(RUNS.slice(0, 3).map(proofState)).toEqual([
      "FINISHED",
      "PARTIAL",
      "NONE",
    ]);
  });

  it("measures only the verified steps of a proof", () => {
    const a = dimensions(proofRoute("run-a", algebraic), RUNS[0]);
    expect([a.tactics, a.characters, a.runtimeSeconds]).toEqual([
      1,
      ALGEBRAIC.replace(/\s+/g, "").length,
      3,
    ]);
    const i = dimensions(proofRoute("run-i", inductive), undefined);
    expect(i.lemmas).toEqual(["base_case", "induction_step"]);
    expect(i.characters).toBe((BASE + STEP).replace(/\s+/g, "").length);
    expect([i.verifiedLemmas, i.runtimeSeconds]).toEqual([2, null]);
  });
});

describe("DimensionTable", () => {
  it("keeps the dimensions apart and reports understandability as not measured", () => {
    render(
      <DimensionTable
        routes={[
          proofRoute("run-a", algebraic),
          proofRoute("run-i", inductive),
        ]}
        runs={RUNS}
      />,
    );
    const table = screen.getByRole("table", {
      name: "Vergleich nach Dimensionen",
    });
    const row = (name: string) =>
      within(table).getByRole("row", { name: new RegExp(`^${name}`) });
    expect(row("Methoden").textContent).toContain(ALGEBRA);
    expect(row("Methoden").textContent).toContain(INDUCTION);
    expect(row("Hilfssätze").textContent).toContain(
      "base_case, induction_step",
    );
    expect(row("Verständlichkeit").textContent).toContain("nicht gemessen");
    expect(within(table).queryByText(/Gesamt|Score/)).toBeNull();
  });
});

describe("ProofExplorer", () => {
  it("compares two different proofs of the same statement", async () => {
    render(<ProofExplorer fetchFn={fetchFn} />);
    const group = await screen.findByRole("article", { name: "∑(2k−1) = n²" });
    expect(within(group).getByText(/Fertiger Beweis/)).toBeTruthy();
    expect(within(group).getByText(/Partieller Beweis/)).toBeTruthy();
    const other = screen.getByRole("article", { name: "Odd sum" });
    expect(
      (within(other).getByRole("button") as HTMLButtonElement).disabled,
    ).toBe(true);
    fireEvent.click(
      within(group).getByRole("button", { name: "Beweise vergleichen" }),
    );
    const comparison = await screen.findByRole("region", {
      name: "Beweisvergleich",
    });
    expect(within(comparison).getAllByRole("article")).toHaveLength(2);
    expect(
      screen.getByRole("table", { name: "Vergleich nach Dimensionen" }),
    ).toBeTruthy();
  });

  it("is reachable from the navigation", async () => {
    render(<App fetchFn={fetchFn} />);
    fireEvent.click(screen.getByRole("button", { name: "Proof Explorer" }));
    expect(
      await screen.findByRole("heading", { name: "Proof Explorer" }),
    ).toBeTruthy();
  });
});
