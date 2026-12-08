import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { RunDetail } from "../api";
import { ClientStateProvider, initialState, type ClientState } from "../state";
import { RunHeader } from "./RunHeader";
import { StatusCards } from "./StatusCards";

afterEach(cleanup);

const detail: RunDetail = {
  run_id: "r1",
  status: "PAUSED",
  last_sequence: 4,
  pause_reason: null,
  state_version: 2,
  metrics: { model_calls_used: 3, tokens_used: 10, runtime_seconds_used: 5 },
  run_metrics: {
    agents_active: 0,
    agents_completed: 1,
    proof_attempts: 11,
    search_branches: 1,
    verified_lemmas: 2,
    verified_proofs: 0,
    open_obligations: 1,
    tokens_used: 10,
    attempts_without_token_count: 0,
  },
  created: null,
  remaining: null,
};

/** A backend that never answers: everything shown must come from the store. */
const silent: typeof fetch = () => new Promise<Response>(() => undefined);

const withRun = (): ClientState => ({
  ...initialState,
  server: { ...initialState.server, runs: { r1: detail } },
});

describe("components on the client store (F-15.15)", () => {
  it("render the run from the server state without own data", () => {
    render(
      <ClientStateProvider initial={withRun()}>
        <RunHeader runId="r1" fetchFn={silent} />
        <StatusCards runId="r1" fetchFn={silent} />
      </ClientStateProvider>,
    );
    // Neither component waits for its own request: both read the shared detail.
    expect(screen.queryByText("Lade Run …")).toBeNull();
    expect(screen.queryByText("Lade Kennzahlen …")).toBeNull();
    expect(screen.getAllByText("Paused")).toHaveLength(2);
    expect(screen.getAllByText("11")).toHaveLength(2);
  });

  it("show the error of the server state", () => {
    render(
      <ClientStateProvider
        initial={{
          ...initialState,
          server: {
            ...initialState.server,
            runErrors: { r1: "NOT_FOUND: r1" },
          },
        }}
      >
        <RunHeader runId="r1" fetchFn={silent} />
        <StatusCards runId="r1" fetchFn={silent} />
      </ClientStateProvider>,
    );
    expect(screen.getAllByRole("alert").map((a) => a.textContent)).toEqual([
      "NOT_FOUND: r1",
      "NOT_FOUND: r1",
    ]);
  });
});
