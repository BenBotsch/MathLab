import {
  act,
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RunDetail, RunMetrics } from "../api";
import { MetricsDashboardView } from "./MetricsDashboard";
import { RunHeader } from "./RunHeader";
import { StatusCards } from "./StatusCards";
import { UPDATE_INTERVAL_MS } from "../updateBatch";
import {
  eventEnvelope,
  metricsView,
  pacedStream,
  sseMessage,
  runMetrics as fullRunMetrics,
} from "../apiFixtures";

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
    if (String(input).includes("/events")) {
      // The nine events the run detail accounts for.
      const after = Number(
        new URL(String(input), "http://x").searchParams.get("after"),
      );
      return ok(
        Array.from({ length: 9 }, (_, i) => eventEnvelope("r1", i + 1)).slice(
          after,
        ),
      );
    }
    const run = details[Math.min(gets, details.length - 1)];
    gets += 1;
    return ok(run);
  };
  return {
    fetchFn,
    send: (seq: number) => push(sseMessage(eventEnvelope("r1", seq))),
    gets: () => gets,
  };
}

const value = (label: string) =>
  screen.getByText(label).nextSibling?.textContent;

/** Advances the fake clock and lets the requests that are due finish. */
const tick = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("StatusCards", () => {
  it("shows runtime and budget use", async () => {
    render(<StatusCards runId="r1" fetchFn={backend([detail()]).fetchFn} />);
    await screen.findByText("Laufzeit");
    expect(value("Laufzeit")).toBe("1 min 5 s von 1 h 0 min 0 s");
    expect(value("Modellaufrufe")).toBe("6 von 40");
    expect(value("Tokens")).toBe("900 von 5000");
  });

  it("repeats neither the status nor a counter of the run header (F-15.30)", async () => {
    const { fetchFn } = backend([detail()]);
    render(
      <>
        <RunHeader runId="r1" fetchFn={fetchFn} />
        <StatusCards runId="r1" fetchFn={fetchFn} />
      </>,
    );
    const cards = await screen.findByRole("region", { name: "Statuskarten" });
    await screen.findByText("Verifizierte Lemmata");
    expect(
      within(cards)
        .getAllByRole("listitem")
        .map((card) => card.firstChild?.textContent),
    ).toEqual(["Laufzeit", "Modellaufrufe", "Tokens"]);
  });

  it("shows no counter twice beside the metrics dashboard (F-15.30)", async () => {
    const run = detail();
    const { container } = render(
      <>
        <RunHeader runId="r1" fetchFn={backend([run]).fetchFn} />
        <MetricsDashboardView run={run} events={[]} />
      </>,
    );
    await screen.findByText("Verifizierte Lemmata");
    const terms = Array.from(container.querySelectorAll("dt"), (term) =>
      String(term.textContent),
    );
    expect(terms).toContain("Aktive Agenten");
    expect(terms).toContain("Abgeschlossene Agenten");
    expect(terms.filter((term, i) => terms.indexOf(term) !== i)).toEqual([]);
  });

  it("shows no percentage for proof progress", async () => {
    const { container } = render(
      <StatusCards runId="r1" fetchFn={backend([detail()]).fetchFn} />,
    );
    await screen.findByText("Laufzeit");
    expect(container.textContent).not.toContain("%");
  });

  it("updates live from the stream", async () => {
    // A fake clock that stands still: the reload cannot be waiting for a batch interval.
    vi.useFakeTimers();
    const fake = backend([
      detail(),
      detail({ run_metrics: runMetrics({ tokens_used: 950 }) }),
    ]);
    render(<StatusCards runId="r1" fetchFn={fake.fetchFn} />);
    await tick(0);
    expect(value("Tokens")).toBe("900 von 5000");
    fake.send(10);
    // A single event after a quiet period reloads at once, not at the end of a batch interval.
    await tick(0);
    expect(value("Tokens")).toBe("950 von 5000");
  });

  it("stops reloading once it is gone, also for a batch still waiting", async () => {
    // A fake clock: on a loaded machine a real pause can outlast the batch interval (F-15.36).
    vi.useFakeTimers();
    const fake = backend([detail()]);
    const { unmount } = render(
      <StatusCards runId="r1" fetchFn={fake.fetchFn} />,
    );
    await tick(0);
    expect(screen.getByText("Laufzeit")).toBeTruthy();
    fake.send(10);
    await tick(0);
    expect(fake.gets()).toBe(2);
    // Event 11 arrives inside the batch interval and waits for its end.
    fake.send(11);
    await tick(UPDATE_INTERVAL_MS / 5);
    expect(fake.gets()).toBe(2);
    unmount();
    await tick(2 * UPDATE_INTERVAL_MS);
    expect(fake.gets()).toBe(2);
  });

  it("handles a run without limits and unmeasured tokens", async () => {
    const fake = backend([
      detail({
        created: null,
        run_metrics: runMetrics({ attempts_without_token_count: 2 }),
      }),
    ]);
    render(<StatusCards runId="r1" fetchFn={fake.fetchFn} />);
    await screen.findByText("Laufzeit");
    expect(value("Modellaufrufe")).toBe("6");
    expect(value("Tokens")).toBe("900 (2 Versuche ohne Tokenzählung)");
  });
});

describe("StatusCards at a high event rate (F-15.23)", () => {
  it("reloads a few times a second for 1000 events a second and ends on the server's state", async () => {
    const events = Array.from({ length: 1000 }, (_, i) =>
      eventEnvelope("r1", i + 1),
    );
    // The server counts the events its stream has sent; the cards show that count.
    let sent = 0;
    let gets = 0;
    const fetchFn: typeof fetch = async (input) => {
      if (String(input).includes("/stream")) {
        return pacedStream(events, (event) => {
          sent = event.sequence;
        });
      }
      if (String(input).includes("/events")) return ok([]);
      gets += 1;
      return ok(detail({ run_metrics: runMetrics({ tokens_used: sent }) }));
    };
    const start = performance.now();
    render(<StatusCards runId="r1" fetchFn={fetchFn} retryMs={60_000} />);
    await waitFor(() => expect(value("Tokens")).toBe("1000 von 5000"), {
      timeout: 25_000,
    });
    const seconds = (performance.now() - start) / 1000;
    // The initial load, the first event at once, then at most four a second. Without batching:
    // about one reload per event.
    expect(gets).toBeLessThanOrEqual(3 + Math.ceil(seconds * 4));
  });
});
