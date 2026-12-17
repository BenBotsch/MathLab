import {
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { RunDetail, RunMetrics } from "../api";
import { RunHeader } from "./RunHeader";
import { StatusCards } from "./StatusCards";
import { metricsView, runMetrics as fullRunMetrics } from "../apiFixtures";

const runMetrics = (over: Partial<RunMetrics> = {}): RunMetrics =>
  fullRunMetrics({
    agents_active: 2,
    agents_completed: 1,
    proof_attempts: 7,
    search_branches: 3,
    verified_lemmas: 4,
    verified_proofs: 0,
    open_obligations: 5,
    tokens_used: 900,
    attempts_without_token_count: 0,
    ...over,
  });

const detail = (over: Partial<RunDetail> = {}): RunDetail => ({
  run_id: "r1",
  status: "RUNNING",
  last_sequence: 9,
  pause_reason: null,
  state_version: 0,
  metrics: metricsView({
    model_calls_used: 6,
    tokens_used: 900,
    runtime_seconds_used: 65,
  }),
  run_metrics: runMetrics(),
  created: {
    problem_id: "p1",
    title: "Odd sum",
    mode: "BLIND_REDISCOVERY",
    max_model_calls: 40,
    max_tokens: 5000,
    max_runtime_seconds: 3600,
    statement_id: "s1",
    statement_hash: "sha256:abc",
    lean_code: "theorem t : True",
  },
  remaining: null,
  ...over,
});

const ok = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200 });

/** A fake backend whose stream emits the events pushed with `send`. */
function backend(details: RunDetail[]) {
  let push: (text: string) => void = () => undefined;
  let gets = 0;
  const fetchFn: typeof fetch = async (input) => {
    if (String(input).includes("/stream")) {
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          push = (text) => controller.enqueue(new TextEncoder().encode(text));
        },
      });
      return new Response(body, { status: 200 });
    }
    const run = details[Math.min(gets, details.length - 1)];
    gets += 1;
    return ok(run);
  };
  return {
    fetchFn,
    send: (seq: number) => push(`id: ${seq}\nevent: x\ndata: {}\n\n`),
    gets: () => gets,
  };
}

const value = (label: string) =>
  screen.getByText(label).nextSibling?.textContent;

afterEach(cleanup);

describe("StatusCards", () => {
  it("shows the F-09.05 run metrics, runtime and budget", async () => {
    render(<StatusCards runId="r1" fetchFn={backend([detail()]).fetchFn} />);
    await screen.findByText("Aktive Agenten");
    expect(value("Aktive Agenten")).toBe("2");
    expect(value("Suchversuche")).toBe("7");
    expect(value("Formal verifizierte Lemmata")).toBe("4");
    expect(value("Offene Teilziele")).toBe("5");
    expect(value("Run-Zustand")).toBe("Running");
    expect(value("Laufzeit")).toBe("1 min 5 s von 1 h 0 min 0 s");
    expect(value("Modellaufrufe")).toBe("6 von 40");
    expect(value("Tokens")).toBe("900 von 5000");
  });

  it("shows the same counts as the run header (F-14.19)", async () => {
    const { fetchFn } = backend([detail()]);
    render(
      <>
        <RunHeader runId="r1" fetchFn={fetchFn} />
        <StatusCards runId="r1" fetchFn={fetchFn} />
      </>,
    );
    await screen.findByText("Formal verifizierte Lemmata");
    await screen.findByText("Verifizierte Lemmata");
    for (const [header, card] of [
      ["Aktive Agenten", "Aktive Agenten"],
      ["Suchversuche", "Suchversuche"],
      ["Verifizierte Lemmata", "Formal verifizierte Lemmata"],
      ["Offene Ziele", "Offene Teilziele"],
    ] as const) {
      const inHeader = within(
        screen.getByRole("banner", { name: "Run-Header" }),
      );
      const inCards = within(
        screen.getByRole("region", { name: "Statuskarten" }),
      );
      expect(inHeader.getByText(header).nextSibling?.textContent).toBe(
        inCards.getByText(card).nextSibling?.textContent,
      );
    }
  });

  it("shows no percentage for proof progress", async () => {
    const { container } = render(
      <StatusCards runId="r1" fetchFn={backend([detail()]).fetchFn} />,
    );
    await screen.findByText("Aktive Agenten");
    expect(container.textContent).not.toContain("%");
  });

  it("updates live from the stream", async () => {
    const fake = backend([
      detail(),
      detail({ run_metrics: runMetrics({ verified_lemmas: 5 }) }),
    ]);
    render(<StatusCards runId="r1" fetchFn={fake.fetchFn} />);
    await screen.findByText("Aktive Agenten");
    expect(value("Formal verifizierte Lemmata")).toBe("4");
    fake.send(10);
    await waitFor(() => expect(value("Formal verifizierte Lemmata")).toBe("5"));
  });

  it("handles a run without limits and unmeasured tokens", async () => {
    const fake = backend([
      detail({
        created: null,
        run_metrics: runMetrics({ attempts_without_token_count: 2 }),
      }),
    ]);
    render(<StatusCards runId="r1" fetchFn={fake.fetchFn} />);
    await screen.findByText("Aktive Agenten");
    expect(value("Modellaufrufe")).toBe("6");
    expect(value("Tokens")).toBe("900 (2 Versuche ohne Tokenzählung)");
  });
});
