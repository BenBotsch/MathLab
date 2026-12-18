import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { comparability, profileEntries, runBudget } from "./agentComparison";
import type { EventEnvelope } from "./api";
import { AgentComparison } from "./components/AgentComparison";

afterEach(cleanup);

let sequence = 0;
function event(
  type: string,
  payload: Record<string, unknown>,
  agent: string | null = null,
  node: string | null = null,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    run_id: "r",
    sequence,
    timestamp: `2026-12-18T10:00:${String(sequence % 60).padStart(2, "0")}Z`,
    type,
    agent_id: agent,
    proof_node_id: node,
    payload,
  } as unknown as EventEnvelope;
}

/** A run with one prover that creates two goals, verifies one and has one rejected step. */
function run(
  budget: { calls: number; tokens: number | null; seconds: number },
  extra: EventEnvelope[] = [],
): EventEnvelope[] {
  return [
    event("run.created", {
      max_model_calls: budget.calls,
      max_tokens: budget.tokens,
      max_runtime_seconds: budget.seconds,
    }),
    event("agent.started", {
      agent_id: "prover",
      agent_version: "1.2",
      execution_id: "x1",
    }),
    event(
      "proof.goal.created",
      { proof_node_id: "n1", agent_id: "prover", execution_id: "x1" },
      "prover",
    ),
    event(
      "proof.goal.created",
      { proof_node_id: "n2", agent_id: "prover", execution_id: "x1" },
      "prover",
    ),
    event("proof.step.proposed", { step_id: "s0" }, "prover", "n1"),
    event(
      "proof.step.verified",
      { step_id: "s0", verification_result_id: "v1" },
      "prover",
    ),
    event(
      "proof.step.rejected",
      { step_id: "s1", failure_code: "MISSING_LEMMA" },
      "prover",
    ),
    event(
      "proof.step.rejected",
      { step_id: "s2", failure_code: null },
      "prover",
    ),
    event(
      "usage.recorded",
      {
        agent_id: "prover",
        execution_id: "x1",
        operation: "model.complete",
        input_tokens: 100,
        output_tokens: 20,
        cost: 0.5,
      },
      "prover",
    ),
    ...extra,
  ];
}

describe("runBudget", () => {
  it("applies run-wide limit changes but not branch changes", () => {
    const events = run({ calls: 10, tokens: null, seconds: 60 }, [
      event("budget.updated", {
        model_calls_used: 1,
        runtime_seconds_used: 1,
        limits: { max_model_calls: 20 },
      }),
      event("budget.updated", {
        model_calls_used: 1,
        runtime_seconds_used: 1,
        branch_id: "b1",
        limits: { max_model_calls: 99 },
      }),
    ]);
    expect(runBudget(events)).toEqual({
      modelCalls: 20,
      tokens: null,
      runtimeSeconds: 60,
    });
  });

  it("is null without run.created", () => {
    expect(runBudget([])).toBeNull();
  });
});

describe("profileEntries", () => {
  it("counts goals, usage and failure classes per agent profile", () => {
    const [entry] = profileEntries(
      "r1",
      run({ calls: 10, tokens: 500, seconds: 60 }),
    );
    expect(entry).toMatchObject({
      agentId: "prover",
      agentVersion: "1.2",
      goalsCreated: 2,
      goalsVerified: 1,
      successRate: 0.5,
      tokens: 120,
      cost: 0.5,
      failures: { MISSING_LEMMA: 1, UNCLASSIFIED: 1 },
    });
  });

  it("leaves the success rate open without a created goal", () => {
    const events = [
      event("run.created", { max_model_calls: 1, max_runtime_seconds: 1 }),
      event("agent.started", {
        agent_id: "a",
        agent_version: "1",
        execution_id: "x",
      }),
    ];
    expect(profileEntries("r", events)[0]?.successRate).toBeNull();
    expect(profileEntries("r", events)[0]?.cost).toBeNull();
  });
});

describe("comparability", () => {
  const a = profileEntries(
    "r1",
    run({ calls: 10, tokens: 500, seconds: 60 }),
  )[0]!;
  const same = profileEntries(
    "r2",
    run({ calls: 10, tokens: 500, seconds: 60 }),
  )[0]!;
  const other = profileEntries(
    "r3",
    run({ calls: 20, tokens: 500, seconds: 60 }),
  )[0]!;

  it("accepts an equal budget", () => {
    expect(comparability([a, same]).comparable).toBe(true);
  });

  it("rejects unequal budgets", () => {
    expect(comparability([a, other])).toMatchObject({ comparable: false });
  });

  it("rejects an unknown budget and a single entry", () => {
    const unknown = { ...a, key: "u", budget: null };
    expect(comparability([a, unknown]).comparable).toBe(false);
    expect(comparability([a]).comparable).toBe(false);
  });
});

describe("AgentComparison", () => {
  const entries = [
    ...profileEntries("r1", run({ calls: 10, tokens: 500, seconds: 60 })),
    ...profileEntries("r2", run({ calls: 10, tokens: 500, seconds: 60 })),
    ...profileEntries("r3", run({ calls: 20, tokens: 500, seconds: 60 })),
  ];

  it("shows the values at an equal budget", () => {
    render(<AgentComparison entries={entries} />);
    fireEvent.click(
      screen.getByRole("checkbox", { name: /prover 1.2 \(r1\)/ }),
    );
    fireEvent.click(
      screen.getByRole("checkbox", { name: /prover 1.2 \(r2\)/ }),
    );
    expect(screen.getByText(/Gleiches Budget/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getAllByText("MISSING_LEMMA 1, UNCLASSIFIED 1")).toHaveLength(
      2,
    );
  });

  it("marks unequal budgets as not comparable and still shows the rows", () => {
    render(<AgentComparison entries={entries} />);
    fireEvent.click(screen.getByRole("checkbox", { name: /\(r1\)/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: /\(r3\)/ }));
    expect(screen.getByRole("alert").textContent).toContain(
      "Nicht vergleichbar",
    );
    expect(screen.queryByText(/Gleiches Budget/)).toBeNull();
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(3);
  });
});
