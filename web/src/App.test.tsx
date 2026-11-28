import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { App } from "./App";

const run = (id: string, status: string, last: number) => ({
  run_id: id,
  status,
  last_sequence: last,
  pause_reason: null,
});

const metrics = {
  agents_active: 1,
  agents_completed: 0,
  proof_attempts: 0,
  search_branches: 0,
  verified_lemmas: 0,
  verified_proofs: 0,
  open_obligations: 1,
  tokens_used: 0,
  attempts_without_token_count: 0,
};

function respond(body: unknown, status = 200): typeof fetch {
  return async () => new Response(JSON.stringify(body), { status });
}

afterEach(cleanup);

describe("App", () => {
  it("shows the runs from GET /runs", async () => {
    const fetchFn = respond({
      runs: [run("a1", "RUNNING", 7), run("b2", "COMPLETED", 12)],
    });
    render(<App fetchFn={fetchFn} />);
    expect(await screen.findByText("a1")).toBeTruthy();
    expect(screen.getByText("COMPLETED")).toBeTruthy();
    expect(screen.getByText("12")).toBeTruthy();
  });

  it("opens the run header when a run is selected", async () => {
    const fetchFn: typeof fetch = async (input) =>
      new Response(
        JSON.stringify(
          String(input).endsWith("/runs")
            ? { runs: [run("a1", "RUNNING", 7)] }
            : {
                ...run("a1", "RUNNING", 7),
                state_version: 0,
                metrics: { model_calls_used: 0, runtime_seconds_used: 0 },
                run_metrics: metrics,
                created: null,
                remaining: null,
                counters: {
                  active_agents: 1,
                  attempts: 0,
                  verified_lemmas: 0,
                  open_goals: 1,
                },
              },
        ),
      );
    render(<App fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    expect(
      await screen.findByRole("banner", { name: "Run-Header" }),
    ).toBeTruthy();
    expect(
      await screen.findByRole("region", { name: "Statuskarten" }),
    ).toBeTruthy();
  });

  it("says when there are no runs", async () => {
    render(<App fetchFn={respond({ runs: [] })} />);
    expect(await screen.findByText("Keine Runs vorhanden.")).toBeTruthy();
  });

  it("shows the API error instead of an empty list", async () => {
    render(
      <App fetchFn={respond({ error: "UNAVAILABLE", message: "down" }, 503)} />,
    );
    expect((await screen.findByRole("alert")).textContent).toBe(
      "UNAVAILABLE: down",
    );
  });

  it("reports an unreachable backend", async () => {
    const fetchFn: typeof fetch = async () => {
      throw new TypeError("fetch failed");
    };
    render(<App fetchFn={fetchFn} />);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Backend nicht erreichbar",
    );
  });
});
