import { cleanup, render, screen } from "@testing-library/react";
import { Profiler } from "react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { pacedStream, sseMessage } from "./apiFixtures";
import { useRunEvents } from "./useRunEvents";

const RUN = "run-1";

function envelope(sequence: number, type = "agent.heartbeat"): EventEnvelope {
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-12-17T12:00:00Z",
    type,
    schema_version: 1,
    run_id: RUN,
    trace_id: "t",
    payload: {},
  };
}

/** Shows how many events the hook holds. */
function Probe({ fetchFn }: { fetchFn: typeof fetch }) {
  const state = useRunEvents(RUN, fetchFn, 60_000);
  return (
    <p>
      {state.kind === "loaded" ? `${state.events.length} events` : state.kind}
    </p>
  );
}

/**
 * A server that has stored the first `stored` events at the first load and all of them at a
 * reload; the stream delivers `live` through `stream`.
 */
function serve(
  events: readonly EventEnvelope[],
  stored: number,
  stream: () => Response,
) {
  const calls = { stored: 0, stream: 0 };
  const fetchFn: typeof fetch = async (input) => {
    const url = new URL(String(input), "http://x");
    if (url.pathname.endsWith("/stream")) {
      calls.stream += 1;
      // One connection is enough; a second one waits, so the test never reconnects.
      return calls.stream === 1
        ? stream()
        : new Promise<Response>(() => undefined);
    }
    calls.stored += 1;
    const known = calls.stored === 1 ? stored : events.length;
    const after = Number(url.searchParams.get("after"));
    return new Response(
      JSON.stringify(events.slice(0, known).filter((e) => e.sequence > after)),
    );
  };
  return { fetchFn, calls };
}

afterEach(cleanup);

describe("useRunEvents", () => {
  it("redraws a few times a second for 1000 events a second and keeps every event", async () => {
    const events = Array.from({ length: 1001 }, (_, i) => envelope(i + 1));
    const { fetchFn } = serve(events, 1, () => pacedStream(events.slice(1)));
    let commits = 0;
    render(
      <Profiler
        id="hook"
        onRender={(_id, phase) => {
          if (phase === "update") commits += 1;
        }}
      >
        <Probe fetchFn={fetchFn} />
      </Profiler>,
    );
    await screen.findByText("1 events");
    const start = performance.now();
    await screen.findByText("1001 events", {}, { timeout: 10_000 });
    const seconds = (performance.now() - start) / 1000;
    // The first batch goes out at once, then at most four a second. Without batching: about 1000.
    expect(commits).toBeLessThanOrEqual(2 + Math.ceil(seconds * 4));
  });

  it("delivers a slow stream without delay", async () => {
    const events = [envelope(1), envelope(2), envelope(3)];
    const { fetchFn } = serve(
      events,
      1,
      () => new Response(sseMessage(events[1]!)),
    );
    render(<Probe fetchFn={fetchFn} />);
    // A single event after a quiet period is not held back for a batch interval.
    expect(
      await screen.findByText("2 events", {}, { timeout: 200 }),
    ).toBeDefined();
  });

  it("reloads after a skipped sequence", async () => {
    const events = [1, 2, 3, 4, 5].map((n) => envelope(n));
    // The stream skips 3 and 4: only 5 arrives; the stored events know all of them.
    const { fetchFn, calls } = serve(
      events,
      2,
      () => new Response(sseMessage(events[4]!)),
    );
    render(<Probe fetchFn={fetchFn} />);
    expect(await screen.findByText("5 events")).toBeDefined();
    expect(calls.stored).toBe(2);
  });

  it("reloads after a message without envelope and keeps the batch's events", async () => {
    const events = [1, 2, 3, 4].map((n) => envelope(n));
    // Event 3 goes out at once; 4 waits in the batch; the message without data reloads.
    const { fetchFn, calls } = serve(
      events,
      2,
      () =>
        new Response(
          `${sseMessage(events[2]!)}${sseMessage(events[3]!)}id: 5\nevent: noise\n\n`,
        ),
    );
    render(<Probe fetchFn={fetchFn} />);
    expect(await screen.findByText("4 events")).toBeDefined();
    expect(calls.stored).toBe(2);
    // The batch interval passes without a second, older state replacing the reloaded one.
    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(screen.getByText("4 events")).toBeDefined();
  });
});
