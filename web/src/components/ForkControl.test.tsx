import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { RunDetail } from "../api";
import { ForkControl } from "./ForkControl";
import { RunHeader } from "./RunHeader";
import { metricsView, runMetrics } from "../apiFixtures";

afterEach(cleanup);

function recorder(status = 202) {
  const calls: { url: string; init: RequestInit | undefined }[] = [];
  const fetchFn = ((input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init });
    const body =
      status === 202
        ? {
            run_id: "r2",
            problem_id: "p",
            statement_id: "s",
            golden_task_id: "g",
          }
        : {
            error: "VALIDATION_ERROR",
            message: "sequence 99 is after the last event",
          };
    return Promise.resolve(new Response(JSON.stringify(body), { status }));
  }) as typeof fetch;
  return { calls, fetchFn };
}

describe("ForkControl", () => {
  it("forks from the replay point and opens the new run", async () => {
    const { calls, fetchFn } = recorder();
    const opened: string[] = [];
    render(
      <ForkControl
        runId="r1"
        at={7}
        fetchFn={fetchFn}
        onForked={(id) => opened.push(id)}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Fork ab Sequenz 7" }));
    await waitFor(() => expect(opened).toEqual(["r2"]));
    expect(calls).toHaveLength(1);
    expect(calls[0]?.url).toMatch(/\/runs\/r1\/fork$/);
    expect(calls[0]?.init?.method).toBe("POST");
    expect(JSON.parse(String(calls[0]?.init?.body))).toEqual({ sequence: 7 });
  });

  it("re-runs live with the same configuration", async () => {
    const { calls, fetchFn } = recorder();
    render(
      <ForkControl
        runId="r1"
        at={null}
        fetchFn={fetchFn}
        onForked={() => {}}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Re-Run" }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(JSON.parse(String(calls[0]?.init?.body))).toEqual({});
  });

  it("shows the server's refusal and opens nothing", async () => {
    const { fetchFn } = recorder(422);
    const opened: string[] = [];
    render(
      <ForkControl
        runId="r1"
        at={99}
        fetchFn={fetchFn}
        onForked={(id) => opened.push(id)}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Fork ab Sequenz 99" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "sequence 99",
    );
    expect(opened).toEqual([]);
  });
});

describe("RunHeader provenance", () => {
  const run = (
    forked_from: { run_id: string; sequence: number | null } | null,
  ): RunDetail => ({
    run_id: "r2",
    status: "RUNNING",
    last_sequence: 1,
    state_version: 1,
    metrics: metricsView({ model_calls_used: 0, runtime_seconds_used: 0 }),
    run_metrics: runMetrics({
      agents_active: 0,
      agents_completed: 0,
      proof_attempts: 0,
      search_branches: 0,
      verified_lemmas: 0,
      verified_proofs: 0,
      open_obligations: 0,
      tokens_used: 0,
      attempts_without_token_count: 0,
    }),
    created: {
      problem_id: "p",
      title: "g08",
      mode: "BLIND_REDISCOVERY",
      max_model_calls: 4,
      max_runtime_seconds: 300,
      statement_id: "s",
      statement_hash: "sha256:abc",
      lean_code: "theorem t : True",
      forked_from,
    },
  });
  const show = (detail: RunDetail) =>
    render(
      <RunHeader
        runId="r2"
        fetchFn={async () =>
          new Response(JSON.stringify(detail), { status: 200 })
        }
      />,
    );

  it("names source run and sequence of a fork", async () => {
    show(run({ run_id: "r1", sequence: 7 }));
    expect(
      (await screen.findByText(/Fork ab Sequenz 7 von/)).textContent,
    ).toContain("r1");
  });

  it("names the source of a re-run and nothing for a new run", async () => {
    show(run({ run_id: "r1", sequence: null }));
    expect(await screen.findByText(/Re-Run von/)).toBeTruthy();
    cleanup();
    show(run(null));
    await screen.findByText("g08");
    expect(screen.queryByText("Herkunft")).toBeNull();
  });
});
