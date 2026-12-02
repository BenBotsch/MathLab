import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { attemptInfo } from "./attempt";
import { NodeInspectorView } from "./components/NodeInspector";
import { eventsUntil } from "./replay";

let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-11-29T12:00:00Z",
    type,
    schema_version: 1,
    run_id: "run-1",
    trace_id: "t",
    payload,
  };
}

const STARTED = {
  attempt_id: "a1",
  agent_id: "prover",
  agent_version: "1.2.0",
  strategy_id: "induction-first",
  setup: {
    environment: {
      lean: "4.9.0",
      mathlib: "abc123",
      solvers: { z3: "4.12", cvc5: null },
    },
    model: { name: "local-llm", version: "2026-10", prompt_version: "p7" },
  },
};

const FINISHED = {
  attempt_id: "a1",
  duration_ms: 1500,
  model_calls: 3,
  input_tokens: 1200,
  output_tokens: null,
  peak_memory_bytes: null,
  retries: 2,
  stop_reason: "SOLVED",
};

function events(): EventEnvelope[] {
  sequence = 0;
  return [
    envelope("proof.attempt.started", STARTED),
    envelope("proof.goal.created", { proof_node_id: "root", goal: "⊢ P" }),
    envelope("proof.expansion.created", {
      expansion_id: "x1",
      goal_node_id: "root",
      action_kind: "TACTIC",
      action: "simp",
      step_id: "s1",
    }),
    envelope("proof.step.proposed", {
      step_id: "s1",
      attempt_id: "a1",
      tactic: "simp",
      state_before_fingerprint: "fp",
    }),
    envelope("proof.attempt.finished", FINISHED),
  ];
}

afterEach(cleanup);

describe("attemptInfo", () => {
  it("matches the stored ProofAttempt of the node's step", () => {
    const info = attemptInfo(events(), "x1")!;
    expect([info.agentId, info.agentVersion, info.strategyId]).toEqual([
      STARTED.agent_id,
      STARTED.agent_version,
      STARTED.strategy_id,
    ]);
    expect([info.model, info.modelVersion, info.promptVersion]).toEqual([
      "local-llm",
      "2026-10",
      "p7",
    ]);
    expect(info.tools).toEqual([
      ["Lean", "4.9.0"],
      ["Mathlib", "abc123"],
      ["cvc5", null],
      ["z3", "4.12"],
    ]);
    expect(info.finished).toEqual({
      durationMs: FINISHED.duration_ms,
      modelCalls: FINISHED.model_calls,
      inputTokens: FINISHED.input_tokens,
      outputTokens: null,
      peakMemoryBytes: null,
      retries: FINISHED.retries,
      stopReason: FINISHED.stop_reason,
    });
  });

  it("has no consumption before the attempt finishes and no attempt for the root", () => {
    expect(attemptInfo(eventsUntil(events(), 4), "x1")!.finished).toBeNull();
    expect(attemptInfo(events(), "root")).toBeNull();
  });
});

describe("AttemptView", () => {
  it("shows the stored values and marks missing ones as not recorded", () => {
    render(<NodeInspectorView events={events()} nodeId="x1" />);
    const section = screen.getByRole("region", {
      name: "Versionen und Ressourcen",
    });
    expect(within(section).getByText("2")).toBeTruthy();
    expect(within(section).getByText("1500 ms")).toBeTruthy();
    expect(within(section).getByText("1200 / nicht erfasst")).toBeTruthy();
    expect(
      within(section).getByText(/Lean 4\.9\.0, Mathlib abc123/),
    ).toBeTruthy();
    expect(within(section).getByText(/prover · v1\.2\.0/)).toBeTruthy();
  });
});

describe("Parameters (F-17.11)", () => {
  function withParameters(params: unknown): EventEnvelope[] {
    const list = events();
    list[0]!.payload = { ...STARTED, strategy_parameters: params };
    return list;
  }
  function shown(list: EventEnvelope[]): string {
    render(<NodeInspectorView events={list} nodeId="x1" />);
    const dt = screen.getByText("Parameter", { selector: "dt" });
    return dt.nextElementSibling!.textContent ?? "";
  }

  it("shows the parameters of the attempt that proposed the tactic", () => {
    const list = withParameters({ depth: 3, mode: "bfs" });
    expect(attemptInfo(list, "x1")!.strategyParameters).toEqual({
      depth: 3,
      mode: "bfs",
    });
    expect(shown(list)).toBe('depth = 3mode = "bfs"');
  });

  it("says none for an empty record", () => {
    expect(shown(withParameters({}))).toBe("keine");
  });

  it("keeps not recorded without parameters and invents no values", () => {
    expect(attemptInfo(events(), "x1")!.strategyParameters).toBeNull();
    expect(shown(events())).toBe("nicht erfasst");
  });
});
