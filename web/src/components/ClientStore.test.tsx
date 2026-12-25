import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { RunDetail } from "../api";
import { DetailLevelContext } from "../detailLevel";
import { ClientStateProvider, initialState, type ClientState } from "../state";
import { RunHeader } from "./RunHeader";
import { StatusCards } from "./StatusCards";
import { metricsView, runMetrics } from "../apiFixtures";

afterEach(cleanup);

const detail: RunDetail = {
  run_id: "r1",
  status: "PAUSED",
  last_sequence: 4,
  pause_reason: null,
  state_version: 2,
  metrics: metricsView({
    model_calls_used: 3,
    tokens_used: 10,
    runtime_seconds_used: 5,
  }),
  run_metrics: runMetrics({
    agents_active: 0,
    agents_completed: 1,
    proof_attempts: 11,
    search_branches: 1,
    verified_lemmas: 2,
    verified_proofs: 0,
    open_obligations: 1,
    tokens_used: 10,
    attempts_without_token_count: 0,
  }),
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
    // Header: status and counters. Cards: token use. Nothing is shown twice (F-15.30).
    expect(screen.getByText("Pausiert")).toBeTruthy();
    expect(screen.getByText("11")).toBeTruthy();
    expect(screen.getByText("Tokens").nextSibling?.textContent).toBe("10");
  });

  it("loads the run again after a failure (F-26.19)", async () => {
    let down = true;
    const fetchFn: typeof fetch = () =>
      down
        ? Promise.reject(new Error("run down"))
        : Promise.resolve(new Response(JSON.stringify(detail)));
    render(
      <ClientStateProvider>
        <RunHeader runId="r1" fetchFn={fetchFn} />
      </ClientStateProvider>,
    );
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Backend nicht erreichbar",
    );

    down = false;
    fireEvent.click(screen.getByRole("button", { name: "Erneut laden" }));
    expect(await screen.findByText("Pausiert")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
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

  it("open the formalisation in the Inspect detail level (F-15.08)", () => {
    const created = {
      problem_id: "p1",
      title: "Odd sum",
      mode: "BLIND_REDISCOVERY" as const,
      max_model_calls: 40,
      max_tokens: 5000,
      max_runtime_seconds: 3600,
      statement_id: "s1",
      statement_hash: "sha256:abc",
      lean_code: "theorem t : True",
    };
    const store = {
      ...initialState,
      server: {
        ...initialState.server,
        runs: { r1: { ...detail, created } },
      },
    };
    const formal = (level: "explore" | "inspect") => {
      cleanup();
      render(
        <DetailLevelContext.Provider value={level}>
          <ClientStateProvider initial={store}>
            <RunHeader runId="r1" fetchFn={silent} />
          </ClientStateProvider>
        </DetailLevelContext.Provider>,
      );
      return (
        screen
          .getByText("Formalisierung")
          .closest("details") as HTMLDetailsElement
      ).open;
    };
    expect(formal("explore")).toBe(false);
    expect(formal("inspect")).toBe(true);
  });
});
