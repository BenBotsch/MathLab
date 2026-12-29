import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "./App";
import { executionSpans, executionTraceIds } from "./agentTrace";
import type { ArchivedSpan, EventEnvelope } from "./api";
import { AgentTraceSpans } from "./components/AgentTraceSpans";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

afterEach(cleanup);

beforeAll(() => {
  // React Flow measures its container; jsdom has no layout engine.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

const span = (
  id: string,
  parent: string | null,
  attributes: ArchivedSpan["attributes"],
  name = "tool.lean.verify",
): ArchivedSpan => ({
  name,
  otel_trace_id: "0".repeat(32),
  span_id: id,
  parent_span_id: parent,
  start: "2026-12-09T12:00:00.000Z",
  end: "2026-12-09T12:00:00.250Z",
  status: "OK",
  attributes,
});

const event = (
  sequence: number,
  type: string,
  payload: Record<string, unknown>,
  trace = "t",
): EventEnvelope => ({
  event_id: `e${sequence}`,
  sequence,
  timestamp: "2026-12-09T12:00:00Z",
  type,
  schema_version: 1,
  run_id: "a1",
  trace_id: trace,
  payload,
});

const SPANS = [
  span("s1", null, { execution_id: "x1", run_id: "a1" }),
  span("s2", "s1", { proof_node_id: "P", run_id: "a1" }, "lean.check"),
  span("s3", null, { execution_id: "x2", run_id: "a1" }),
];

beforeAll(() => loadViews("#/active-runs?run=a1&tab=graph"), LOAD_HOOK_MS);

describe("executionSpans", () => {
  it("returns the execution's tool spans with the spans below them", () => {
    const rows = executionSpans(SPANS, "x1");
    expect(rows.map((r) => [r.span.span_id, r.depth, r.proofNodeId])).toEqual([
      ["s1", 0, null],
      ["s2", 1, "P"],
    ]);
  });

  it("returns nothing for an execution without spans", () => {
    expect(executionSpans(SPANS, "unknown")).toEqual([]);
  });

  it("collects the distinct trace ids of an execution's events", () => {
    const events = [
      event(1, "agent.started", { execution_id: "x1" }, "t1"),
      event(2, "agent.tool.called", { execution_id: "x1" }, "t1"),
      event(3, "agent.tool.called", { execution_id: "x2" }, "t2"),
      event(4, "agent.tool.called", { execution_id: "x1" }, "t3"),
    ];
    expect(executionTraceIds(events, "x1")).toEqual(["t1", "t3"]);
  });
});

describe("AgentTraceSpans", () => {
  const events = [event(1, "agent.started", { execution_id: "x1" })];

  it("says when the span archive is not configured", async () => {
    render(
      <AgentTraceSpans
        runId="a1"
        executionId="x1"
        events={events}
        onSelectNode={() => {}}
        fetchFn={async () => new Response("{}", { status: 503 })}
      />,
    );
    expect(
      await screen.findByText("Span-Archiv nicht konfiguriert."),
    ).toBeTruthy();
  });

  it("offers no node link for a span without proof node", async () => {
    render(
      <AgentTraceSpans
        runId="a1"
        executionId="x1"
        events={events}
        onSelectNode={() => {}}
        fetchFn={async () =>
          new Response(
            JSON.stringify({
              run_id: "a1",
              trace_id: "t",
              events: [],
              spans: [span("s1", null, { execution_id: "x1" })],
            }),
          )
        }
      />,
    );
    expect(await screen.findByText("tool.lean.verify")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /im Inspector öffnen/ })).toBe(
      null,
    );
  });
});

describe("App (F-18.05)", () => {
  it("opens the proof node of a span in the inspector", async () => {
    const events = [
      event(1, "proof.goal.created", {
        proof_node_id: "P",
        goal: "Haupttheorem",
      }),
      event(2, "agent.started", {
        execution_id: "x1",
        agent_id: "verifier",
        agent_version: "1",
      }),
    ];
    const urls: string[] = [];
    const fetchFn = (async (input) => {
      const url = String(input);
      urls.push(url);
      const body = url.endsWith("/runs")
        ? {
            runs: [
              {
                run_id: "a1",
                title: "a1",
                status: "RUNNING",
                last_sequence: 2,
                pause_reason: null,
              },
            ],
          }
        : url.includes("/traces/t")
          ? { run_id: "a1", trace_id: "t", events, spans: SPANS }
          : url.includes("/events")
            ? url.includes("after=0")
              ? events
              : []
            : url.endsWith("/proof-graph")
              ? { run_id: "a1", sequence: 2, graph: { nodes: {}, steps: {} } }
              : null;
      return body === null
        ? new Response(null, { status: 503 })
        : new Response(JSON.stringify(body));
    }) as typeof fetch;
    render(<App fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    fireEvent.click(await screen.findByRole("button", { name: "verifier" }));
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Knoten P im Inspector öffnen",
      }),
    );
    const inspector = screen.getByRole("region", { name: "Detail Inspector" });
    await waitFor(() =>
      expect(inspector.textContent).toContain("Haupttheorem"),
    );
    expect(urls.some((u) => u.endsWith("/runs/a1/traces/t"))).toBe(true);
  });
});
