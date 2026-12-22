import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventEnvelope } from "./api";
import { ProofGraph } from "./components/ProofGraph";
import { StatusCards } from "./components/StatusCards";
import { eventEnvelope, sseMessage } from "./apiFixtures";
import { subscribeRun, type RunSubscriber } from "./runStream";
import { useRunEvents } from "./useRunEvents";

const RUN = "run-1";
const events = [1, 2, 3, 4].map((n) => eventEnvelope(RUN, n));

/** A backend with the given stored events and a stream the test feeds with `send`. */
function backend(stored: () => readonly EventEnvelope[]) {
  const calls = { load: 0, stream: 0 };
  let push: (text: string) => void = () => undefined;
  let signal: AbortSignal | null | undefined;
  const fetchFn: typeof fetch = async (input, init) => {
    const url = new URL(String(input), "http://x");
    if (url.pathname.endsWith("/stream")) {
      calls.stream += 1;
      signal = init?.signal;
      return new Response(
        new ReadableStream<Uint8Array>({
          start(controller) {
            push = (text) => controller.enqueue(new TextEncoder().encode(text));
          },
        }),
      );
    }
    calls.load += 1;
    const after = Number(url.searchParams.get("after"));
    return new Response(
      JSON.stringify(stored().filter((e) => e.sequence > after)),
    );
  };
  return {
    fetchFn,
    calls,
    send: (event: EventEnvelope) => push(sseMessage(event)),
    aborted: () => signal?.aborted,
  };
}

const subscriber = (): RunSubscriber => ({
  onLoad: vi.fn(),
  onEvents: vi.fn(),
  onFailed: vi.fn(),
});

function Probe({ name, fetchFn }: { name: string; fetchFn: typeof fetch }) {
  const state = useRunEvents(RUN, fetchFn);
  return (
    <p>
      {name}: {state.kind === "loaded" ? state.events.length : state.kind}
    </p>
  );
}

afterEach(cleanup);

describe("shared run stream (F-19.14)", () => {
  it("serves graph, status cards and event list with one load and one stream", async () => {
    const fake = backend(() => events.slice(0, 2));
    let graphs = 0;
    const fetchFn: typeof fetch = async (input, init) => {
      const path = new URL(String(input), "http://x").pathname;
      if (path.endsWith("/proof-graph")) {
        graphs += 1;
        // The first answer fails: the graph asks again by itself.
        if (graphs === 1) return new Response("", { status: 500 });
        return new Response(
          JSON.stringify({
            run_id: RUN,
            sequence: 2,
            graph: { attempts: {}, nodes: {}, steps: {} },
          }),
        );
      }
      if (/\/runs\/[^/]+$/.test(path)) return new Response("", { status: 500 });
      return fake.fetchFn(input, init);
    };
    render(
      <>
        <ProofGraph runId={RUN} fetchFn={fetchFn} retryMs={10} />
        <StatusCards runId={RUN} fetchFn={fetchFn} retryMs={10} />
        <Probe name="list" fetchFn={fetchFn} />
      </>,
    );
    await screen.findByText("list: 2");
    await vi.waitFor(() => expect(graphs).toBe(2));
    await vi.waitFor(() =>
      expect(screen.queryByText("Beweisgraph nicht ladbar")).toBeNull(),
    );
    expect(fake.calls).toEqual({ load: 1, stream: 1 });
  });

  it("retries a failed reload and stops retrying once no view is left", async () => {
    const fake = backend(() => events.slice(0, 1));
    let down = false;
    let attempts = 0;
    const fetchFn: typeof fetch = async (input, init) => {
      if (down && !String(input).includes("/stream")) {
        attempts += 1;
        throw new TypeError("offline");
      }
      return fake.fetchFn(input, init);
    };
    const view = subscriber();
    const leave = subscribeRun(RUN, view, fetchFn, 10);
    await vi.waitFor(() => expect(fake.calls.stream).toBe(1));
    down = true;
    fake.send(events[2]!);
    await vi.waitFor(() => expect(attempts).toBeGreaterThan(2));
    leave();
    const before = attempts;
    await new Promise((resolve) => setTimeout(resolve, 60));
    expect(attempts).toBe(before);
  });

  it("loads once and opens one stream for all views of a run", async () => {
    const fake = backend(() => events.slice(0, 2));
    render(
      <>
        <Probe name="a" fetchFn={fake.fetchFn} />
        <Probe name="b" fetchFn={fake.fetchFn} />
        <Probe name="c" fetchFn={fake.fetchFn} />
      </>,
    );
    await screen.findByText("c: 2");
    await vi.waitFor(() => expect(fake.calls.stream).toBe(1));
    fake.send(events[2]!);
    for (const name of ["a", "b", "c"]) await screen.findByText(`${name}: 3`);
    expect(fake.calls).toEqual({ load: 1, stream: 1 });
  });

  it("gives a late view the current events and closes with the last one", async () => {
    const fake = backend(() => events.slice(0, 2));
    const first = subscriber();
    const late = subscriber();
    const leaveFirst = subscribeRun(RUN, first, fake.fetchFn);
    await vi.waitFor(() => expect(fake.calls.stream).toBe(1));
    const leaveLate = subscribeRun(RUN, late, fake.fetchFn);
    expect(late.onLoad).toHaveBeenCalledWith(
      expect.objectContaining({ lastSequence: 2 }),
      2,
    );
    leaveFirst();
    expect(fake.aborted()).toBe(false);
    leaveLate();
    expect(fake.aborted()).toBe(true);
    expect(fake.calls).toEqual({ load: 1, stream: 1 });
  });

  it("does not lose an event that arrives during a reload", async () => {
    // The reload after the gap answers without event 4, which arrives while it runs.
    let known = 1;
    const fake = backend(() => events.slice(0, known));
    let release: () => void = () => undefined;
    let loads = 0;
    const fetchFn: typeof fetch = async (input, init) => {
      const response = await fake.fetchFn(input, init);
      if (!String(input).includes("/stream") && (loads += 1) === 2)
        await new Promise<void>((resolve) => (release = resolve));
      return response;
    };
    const view = subscriber();
    const leave = subscribeRun(RUN, view, fetchFn);
    await vi.waitFor(() => expect(fake.calls.stream).toBe(1));
    known = 3;
    fake.send(events[2]!);
    await vi.waitFor(() => expect(loads).toBe(2));
    known = 4;
    fake.send(events[3]!);
    await new Promise((resolve) => setTimeout(resolve, 20));
    release();
    await vi.waitFor(() =>
      expect(view.onLoad).toHaveBeenLastCalledWith(
        expect.objectContaining({ lastSequence: 4 }),
        4,
      ),
    );
    leave();
  });

  it("retries a failed load while a view shows the run", async () => {
    const fake = backend(() => events.slice(0, 2));
    let fail = true;
    const fetchFn: typeof fetch = async (input, init) => {
      if (fail) {
        fail = false;
        throw new TypeError("offline");
      }
      return fake.fetchFn(input, init);
    };
    const view = subscriber();
    const leave = subscribeRun(RUN, view, fetchFn, 10);
    await vi.waitFor(() => expect(view.onLoad).toHaveBeenCalled());
    expect(view.onFailed).toHaveBeenCalledTimes(1);
    leave();
  });
});
