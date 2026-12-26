import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope, RunDetail, RunMetrics } from "./api";
import { MetricsDashboardView } from "./components/MetricsDashboard";
import {
  costPerProof,
  estimateSeries,
  formalSuccess,
  solverErrorRate,
  verifiedSteps,
} from "./metrics";
import { metricsView, runMetrics } from "./apiFixtures";

let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-12-08T12:00:00Z",
    type,
    schema_version: 1,
    run_id: "r1",
    trace_id: "t",
    payload,
  };
}

const BASE: RunMetrics = runMetrics({
  agents_active: 1,
  agents_completed: 2,
  proof_attempts: 3,
  search_branches: 4,
  verified_lemmas: 5,
  verified_proofs: 0,
  open_obligations: 6,
  tokens_used: 700,
  attempts_without_token_count: 0,
});

function run(metrics: Partial<RunMetrics> = {}): RunDetail {
  return {
    run_id: "r1",
    status: "RUNNING",
    metrics: metricsView({ model_calls_used: 1, runtime_seconds_used: 1 }),
    run_metrics: { ...BASE, ...metrics },
    state_version: 1,
  } as unknown as RunDetail;
}

function events(): EventEnvelope[] {
  sequence = 0;
  return [
    envelope("proof.node.assessed", {
      proof_node_id: "n1",
      estimated_solvability: 0.4,
      estimator: "model-a",
      basis: "MODEL_ESTIMATE",
    }),
    envelope("proof.step.verified", {
      step_id: "s1",
      verification_result_id: "v1",
    }),
    // Without a verifier result the step is not counted.
    envelope("proof.step.verified", { step_id: "s2" }),
    envelope("proof.attempt.finished", {
      attempt_id: "a1",
      estimated_solvability: 0.7,
    }),
    envelope("proof.attempt.finished", {
      attempt_id: "a2",
      estimated_solvability: null,
    }),
  ];
}

afterEach(cleanup);

describe("metrics viewmodel", () => {
  it("reports formal success only with a verified proof", () => {
    expect(formalSuccess(run().run_metrics)).toBe("NOT_PROVEN");
    expect(formalSuccess(run({ verified_proofs: 1 }).run_metrics)).toBe(
      "PROVEN",
    );
  });

  it("computes error rate and cost per proof only when measured", () => {
    expect(solverErrorRate(run().run_metrics)).toBeNull();
    expect(
      solverErrorRate(run({ checks: 4, failed_checks: 1 }).run_metrics),
    ).toBe(0.25);
    expect(costPerProof(run({ cost: 2 }).run_metrics)).toBeNull();
    expect(costPerProof(run({ cost: 2, verified_proofs: 4 }).run_metrics)).toBe(
      0.5,
    );
    expect(costPerProof(run({ verified_proofs: 4 }).run_metrics)).toBeNull();
  });

  it("collects value estimates and verified steps from the events", () => {
    const series = estimateSeries(events());
    expect(series.map((p) => [p.value, p.basis])).toEqual([
      [0.4, "MODEL_ESTIMATE"],
      [0.7, "ATTEMPT"],
    ]);
    expect(verifiedSteps(events())).toBe(1);
  });
});

describe("MetricsDashboardView", () => {
  it("shows formal success as a status without a percentage", () => {
    render(
      <MetricsDashboardView run={run({ verified_proofs: 1 })} events={[]} />,
    );
    const quality = screen.getByRole("region", { name: "Qualitätsmetriken" });
    const status = within(quality).getByText(/formal bewiesen/);
    expect(status.getAttribute("data-status")).toBe("PROVEN");
    expect(status.textContent).not.toMatch(/%/);
  });

  it("labels solvability and value estimate as estimates", () => {
    render(
      <MetricsDashboardView
        run={run({
          estimated_solvability: {
            kind: "ESTIMATE",
            value: 0.6,
            source_attempt_id: "a1",
          },
        })}
        events={events()}
      />,
    );
    const solvability = screen.getByText(
      "Geschätzte Lösbarkeit",
    ).nextElementSibling!;
    expect(solvability.textContent).toContain("Schätzung:");
    expect(solvability.textContent).toContain("keine Gewissheit");
    const value = screen.getByRole("region", { name: "Value Estimate" });
    expect(value.textContent).toContain("(Schätzung)");
    expect(value.textContent).toContain("Unsicherheit: nicht erfasst");
    expect(within(value).getByRole("img").getAttribute("aria-label")).toContain(
      "2 Werten",
    );
  });

  it.each([
    [0, "0.00 von 1"],
    [0.75, "0.75 von 1"],
    [0.9999, "0.99 von 1"],
    [1, "1.00 von 1"],
  ])("rounds verified progress %f down to %s", (value, text) => {
    render(
      <MetricsDashboardView
        run={run({ verified_progress: value })}
        events={[]}
      />,
    );
    const row = screen.getByText("Geprüfter Fortschritt");
    expect(row.nextElementSibling!.textContent).toBe(text);
  });

  it("marks unmeasured run figures as not recorded", () => {
    render(<MetricsDashboardView run={run()} events={[]} />);
    expect(screen.getByText("CPU-Zeit").nextElementSibling!.textContent).toBe(
      "nicht erfasst",
    );
    expect(
      screen.getByText("Solver-Fehlerrate").nextElementSibling!.textContent,
    ).toBe("nicht erfasst");
    expect(screen.getByText("Keine Schätzungen erfasst.")).toBeTruthy();
  });
});
