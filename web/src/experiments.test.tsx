import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { ExperimentExplorer } from "./components/ExperimentExplorer";
import { foldAttempts, searchAttempts } from "./experiments";

afterEach(cleanup);

function envelopes(
  run: string,
  list: [string, Record<string, unknown>, string | null][],
): EventEnvelope[] {
  return list.map(([type, payload, agent], i) => ({
    event_id: `${run}-${i}`,
    sequence: i + 1,
    timestamp: `2026-12-01T12:00:${String(i).padStart(2, "0")}Z`,
    type,
    schema_version: 1,
    run_id: run,
    trace_id: "t",
    payload,
    agent_id: agent,
    proof_node_id: null,
  }));
}

const setup = {
  environment: { lean: "4.9", mathlib: "abc" },
  model: { name: "m-1", prompt_version: "p7", weights: null },
  seed: 42,
  hardware: null,
};
const r1 = envelopes("r1", [
  [
    "proof.attempt.started",
    {
      attempt_id: "att-1",
      problem_id: "prob",
      agent_id: "prover",
      strategy_id: "induction",
      parent_attempt_id: null,
      setup,
    },
    "prover",
  ],
  [
    "proof.step.proposed",
    { attempt_id: "att-1", step_id: "s1", tactic: "intro n" },
    null,
  ],
  [
    "proof.step.verified",
    { step_id: "s1", verification_result_id: "v1" },
    null,
  ],
  ["agent.tool.called", { agent_id: "prover", tool: "lean.check" }, "prover"],
  [
    "proof.step.proposed",
    { attempt_id: "att-1", step_id: "s2", tactic: "simp" },
    null,
  ],
  [
    "proof.step.rejected",
    {
      step_id: "s2",
      failure_code: "TACTIC_FAILED",
      message: "simp made no progress",
    },
    null,
  ],
  [
    "proof.attempt.finished",
    {
      attempt_id: "att-1",
      duration_ms: 1200,
      stop_reason: "budget",
      peak_memory_bytes: null,
    },
    null,
  ],
]);
const r2 = envelopes("r2", [
  [
    "proof.attempt.started",
    { attempt_id: "att-2", agent_id: "x", setup: null },
    "x",
  ],
]);

describe("foldAttempts", () => {
  it("collects setup, steps, tools, failures and outcome of an attempt", () => {
    const [a] = foldAttempts(r1);
    expect(a?.tactics).toEqual(["intro n", "simp"]);
    expect(a?.verifiedSteps).toBe(1);
    expect(a?.tools).toEqual(["lean.check"]);
    expect(a?.failures).toEqual([
      {
        stepId: "s2",
        failureCode: "TACTIC_FAILED",
        message: "simp made no progress",
      },
    ]);
    expect(a?.outcome?.stop_reason).toBe("budget");
  });

  it("does not count a verified step without a checker result", () => {
    const events = envelopes("r", [
      ["proof.attempt.started", { attempt_id: "a" }, null],
      ["proof.step.proposed", { attempt_id: "a", step_id: "s" }, null],
      [
        "proof.step.verified",
        { step_id: "s", verification_result_id: null },
        null,
      ],
    ]);
    expect(foldAttempts(events)[0]?.verifiedSteps).toBe(0);
  });
});

describe("searchAttempts", () => {
  const all = [...foldAttempts(r1), ...foldAttempts(r2)];
  it.each([
    ["att-2", ["att-2"]],
    ["ATT", ["att-1", "att-2"]],
    ["m-1", ["att-1"]],
    ["tactic_failed", ["att-1"]],
    ["", ["att-1", "att-2"]],
    ["nope", []],
  ])("finds %s", (query, ids) => {
    expect(searchAttempts(all, query).map((a) => a.attemptId)).toEqual(ids);
  });
});

describe("ExperimentExplorer", () => {
  it("finds an attempt by ID and shows its mandatory fields", async () => {
    const events: Record<string, EventEnvelope[]> = { r1, r2 };
    const fetchFn = ((input: RequestInfo | URL) => {
      const url = String(input);
      const run = /\/runs\/(r\d)\/events\?after=(\d+)/.exec(url);
      const body = url.endsWith("/runs")
        ? {
            runs: ["r1", "r2"].map((id) => ({
              run_id: id,
              status: "RUNNING",
              last_sequence: 1,
            })),
          }
        : run?.[2] === "0"
          ? (events[run[1] ?? ""] ?? [])
          : [];
      return Promise.resolve(
        new Response(JSON.stringify(body), { status: 200 }),
      );
    }) as typeof fetch;
    render(<ExperimentExplorer fetchFn={fetchFn} />);
    fireEvent.change(await screen.findByRole("searchbox"), {
      target: { value: "att-1" },
    });
    expect(screen.queryByText("att-2")).toBeNull();
    const runLink = () =>
      screen
        .getAllByRole("link", { name: "r1" })
        .map((a) => a.getAttribute("href"));
    expect(runLink()).toEqual(["#/active-runs?run=r1"]);
    fireEvent.click(screen.getByRole("button", { name: "att-1" }));
    // The table row and the detail both lead to the run.
    expect(runLink()).toHaveLength(2);
    const detail = screen.getByRole("article", { name: "Versuch att-1" });
    expect(detail.textContent).toContain("induction");
    expect(detail.textContent).toContain('"prompt_version":"p7"');
    expect(detail.textContent).toContain("seed42");
    expect(detail.textContent).toContain("hardwarenicht erfasst");
    expect(detail.textContent).toContain("peak_memory_bytesnicht erfasst");
    expect(detail.textContent).toContain(
      "TACTIC_FAILED: simp made no progress",
    );
    expect(detail.textContent).toContain("lean.check");
  });
});
