import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { RunDetail } from "../api";
import { RunHeader, formatDuration } from "./RunHeader";

const detail = (over: Partial<RunDetail> = {}): RunDetail => ({
  run_id: "r1",
  status: "RUNNING",
  last_sequence: 9,
  pause_reason: null,
  state_version: 3,
  metrics: { model_calls_used: 28, runtime_seconds_used: 3475 },
  run_metrics: {
    agents_active: 2,
    agents_completed: 0,
    proof_attempts: 5,
    search_branches: 0,
    verified_lemmas: 1,
    verified_proofs: 0,
    open_obligations: 4,
    tokens_used: 0,
    attempts_without_token_count: 0,
  },
  created: {
    problem_id: "p1",
    title: "Infinitude of primes",
    mode: "BLIND_REDISCOVERY",
    max_model_calls: 40,
    max_tokens: null,
    max_runtime_seconds: 3600,
    natural_statement: "There are infinitely many primes.",
    statement_id: "s1",
    statement_hash: "sha256:abc",
    lean_code: "theorem t : True",
  },
  remaining: { model_calls: 12, tokens: null, runtime_seconds: 125 },
  counters: {
    active_agents: 2,
    attempts: 5,
    verified_lemmas: 1,
    open_goals: 4,
  },
  ...over,
});

const ok = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200 });

afterEach(cleanup);

describe("RunHeader", () => {
  it("shows every element of the run header", async () => {
    render(<RunHeader runId="r1" fetchFn={async () => ok(detail())} />);
    expect(await screen.findByText("Infinitude of primes")).toBeTruthy();
    for (const text of [
      "r1",
      "Blind Rediscovery",
      "Running",
      "40 Modellaufrufe, 1 h 0 min 0 s",
      "12 Modellaufrufe, 2 min 5 s",
      "There are infinitely many primes.",
      "theorem t : True",
      "sha256:abc",
      "Live-Ansicht",
    ]) {
      expect(screen.getByText(text)).toBeTruthy();
    }
    const counters: [string, string][] = [
      ["Aktive Agenten", "2"],
      ["Suchversuche", "5"],
      ["Verifizierte Lemmata", "1"],
      ["Offene Ziele", "4"],
    ];
    for (const [label, value] of counters) {
      expect(screen.getByText(label).nextSibling?.textContent).toBe(value);
    }
    for (const name of [
      "Pause",
      "Resume",
      "Stop",
      "Export",
      "Run vergleichen",
    ]) {
      expect(screen.getByRole("button", { name })).toBeTruthy();
    }
    expect(screen.getByRole("button", { name: "Export" })).toHaveProperty(
      "disabled",
      true,
    );
  });

  it("changes the status only after the backend acknowledges", async () => {
    let ack: (r: Response) => void = () => undefined;
    const bodies: string[] = [];
    const fetchFn: typeof fetch = async (input, init) => {
      if (String(input).endsWith("/commands")) {
        bodies.push(String(init?.body));
        return new Promise<Response>((resolve) => (ack = resolve));
      }
      return ok(detail(bodies.length ? { status: "PAUSED" } : {}));
    };
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));
    expect(await screen.findByText("Warte auf Bestätigung …")).toBeTruthy();
    expect(screen.getByText("Running")).toBeTruthy();
    expect(JSON.parse(bodies[0] ?? "{}")).toMatchObject({
      type: "run.pause",
      expected_state_version: 3,
    });
    ack(ok({ run_status: "PAUSED", state_version: 4 }));
    expect(await screen.findByText("Paused")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Resume" })).toHaveProperty(
      "disabled",
      false,
    );
  });

  it("sends no stop without confirmation", async () => {
    let commands = 0;
    const fetchFn: typeof fetch = async (input) => {
      if (String(input).endsWith("/commands")) commands += 1;
      return ok(detail());
    };
    render(<RunHeader runId="r1" fetchFn={fetchFn} confirmFn={() => false} />);
    fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
    expect(commands).toBe(0);
  });

  it("shows a rejected command and keeps the status", async () => {
    const fetchFn: typeof fetch = async (input) =>
      String(input).endsWith("/commands")
        ? new Response(
            JSON.stringify({ error: "CONFLICT", message: "stale version" }),
            { status: 409 },
          )
        : ok(detail());
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "CONFLICT: stale version",
    );
    expect(screen.getByText("Running")).toBeTruthy();
  });

  it("handles a run without header data", async () => {
    render(
      <RunHeader
        runId="r1"
        fetchFn={async () =>
          ok(detail({ status: "COMPLETED", created: null, remaining: null }))
        }
      />,
    );
    expect(await screen.findByText("Unbekanntes Problem")).toBeTruthy();
    expect(screen.getByText("Completed")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Stop" })).toHaveProperty(
      "disabled",
      true,
    );
    await waitFor(() =>
      expect(screen.queryByText("Formalisierung")).toBeNull(),
    );
  });

  it("formats durations", () => {
    expect(formatDuration(5)).toBe("5 s");
    expect(formatDuration(3725)).toBe("1 h 2 min 5 s");
  });
});
