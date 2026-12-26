import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { RunDetail } from "../api";
import { NO_REPORT } from "./ReportExport";
import { RunHeader, formatDuration } from "./RunHeader";
import { metricsView, runMetrics } from "../apiFixtures";

const detail = (over: Partial<RunDetail> = {}): RunDetail => ({
  run_id: "r1",
  status: "RUNNING",
  last_sequence: 9,
  pause_reason: null,
  state_version: 3,
  metrics: metricsView({ model_calls_used: 28, runtime_seconds_used: 3475 }),
  run_metrics: runMetrics({
    agents_active: 2,
    agents_completed: 0,
    proof_attempts: 5,
    search_branches: 0,
    verified_lemmas: 1,
    verified_proofs: 0,
    open_obligations: 4,
    tokens_used: 0,
    attempts_without_token_count: 0,
  }),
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
      "Läuft",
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
    expect(
      screen.getByRole("button", { name: "Run vergleichen" }),
    ).toHaveProperty("disabled", true);
  });

  it("offers the newest report version for export (F-15.37)", async () => {
    const version = (n: number) => ({ report_id: `id${n}`, version: n });
    const reports = [version(1), version(2)];
    const fetchFn: typeof fetch = async (input) =>
      String(input).endsWith("/reports")
        ? ok({ run_id: "r1", reports })
        : ok(detail());
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "Export" }));
    expect(
      await screen.findByRole("group", { name: "Export von Version 2" }),
    ).toBeTruthy();
    for (const name of ["Markdown", "LaTeX", "PDF", "Lean"])
      expect(screen.getByRole("button", { name })).toBeTruthy();
  });

  it("says why a run without report cannot be exported", async () => {
    const fetchFn: typeof fetch = async (input) =>
      String(input).endsWith("/reports")
        ? ok({ run_id: "r1", reports: [] })
        : ok(detail());
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "Export" }));
    expect(await screen.findByText(NO_REPORT)).toBeTruthy();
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
    expect(screen.getByText("Läuft")).toBeTruthy();
    expect(JSON.parse(bodies[0] ?? "{}")).toMatchObject({
      type: "run.pause",
      expected_state_version: 3,
    });
    ack(ok({ run_status: "PAUSED", state_version: 4 }));
    expect(await screen.findByText("Pausiert")).toBeTruthy();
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
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("Run wirklich stoppen?");
    expect(commands).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    fireEvent.keyDown(screen.getByRole("alertdialog"), { key: "Escape" });
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(commands).toBe(0);
  });

  it("sends the stop with confirm after the dialog is confirmed", async () => {
    const bodies: unknown[] = [];
    const fetchFn: typeof fetch = async (input, init) => {
      if (String(input).endsWith("/commands")) {
        bodies.push(JSON.parse(String(init?.body)));
        return ok({ run_status: "CANCELLED", state_version: 4 });
      }
      return ok(detail());
    };
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
    expect(document.activeElement?.textContent).toBe("Abbrechen");
    fireEvent.click(screen.getByRole("button", { name: "Run stoppen" }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({
      type: "run.stop",
      parameters: { confirm: true },
    });
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("pauses without asking", async () => {
    let commands = 0;
    const fetchFn: typeof fetch = async (input) => {
      if (String(input).endsWith("/commands")) {
        commands += 1;
        return ok({ run_status: "PAUSED", state_version: 4 });
      }
      return ok(detail());
    };
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    await waitFor(() => expect(commands).toBe(1));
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
      "Konflikt: stale version",
    );
    expect(screen.getByText("Läuft")).toBeTruthy();
  });

  it("shows no formalisation for a problem intake (F-22.10)", async () => {
    const run = detail();
    const intake = {
      ...run.created!,
      statement_id: null,
      statement_hash: null,
      lean_code: null,
    };
    render(
      <RunHeader
        runId="r1"
        fetchFn={async () => ok({ ...run, created: null, intake })}
      />,
    );
    expect(await screen.findByText("Infinitude of primes")).toBeTruthy();
    expect(screen.queryByText("Formalisierung")).toBeNull();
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
    expect(screen.getByText("Abgeschlossen")).toBeTruthy();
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

describe("RunHeader in replay", () => {
  it("is marked as replay and sends no command to the Control API", async () => {
    const posts: string[] = [];
    const fetchFn: typeof fetch = async (input, init) => {
      if (init?.method === "POST") posts.push(String(input));
      return ok(detail({ status: "RUNNING" }));
    };
    render(<RunHeader runId="r1" fetchFn={fetchFn} replayAt={5} />);
    expect(
      await screen.findByText("Replay · Sequenz 5 · schreibgeschützt"),
    ).toBeTruthy();
    expect(screen.queryByText("Live-Ansicht")).toBeNull();
    for (const name of ["Pause", "Resume", "Stop"]) {
      const button = screen.getByRole("button", { name });
      expect(button).toHaveProperty("disabled", true);
      fireEvent.click(button);
    }
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(posts).toEqual([]);
  });
});
