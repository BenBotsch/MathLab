// Deterministic replay tests (UI §20 criterion 5; F-19.09).
//
// The live path takes the demo run event by event, the way the event stream delivers it
// (`project`, `applyGraphDelta`). The replay path starts from a snapshot at sequence k and
// applies the events after it. At every compared sequence n both paths must yield the same
// UI state: the reconstructed run state, the proof graph status and the rendered timeline and
// agent list.

import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope, ProofGraphResponse } from "./api";
import { AgentExplorerView } from "./components/AgentExplorer";
import { TimelineView } from "./components/Timeline";
import { DEMO_EVENTS, DEMO_RUN, MOMENTS } from "./fixtures/demoRun";
import { applyGraphDelta } from "./proofGraph";
import { eventsUntil, reconstruct, replayGraph } from "./replay";
import { emptyProjection, project, type EventProjection } from "./state";

interface Snapshot {
  readonly projection: EventProjection;
  readonly graph: ProofGraphResponse;
}

const EMPTY: Snapshot = {
  projection: emptyProjection(DEMO_RUN),
  graph: {
    run_id: DEMO_RUN,
    sequence: 0,
    graph: { attempts: {}, nodes: {}, steps: {} },
  },
};

const apply = (state: Snapshot, events: readonly EventEnvelope[]): Snapshot =>
  events.reduce(
    (s, e) => ({
      projection: project(s.projection, [e]),
      graph: applyGraphDelta(s.graph, e),
    }),
    state,
  );

/** Live state at `n`: every event applied one by one as the stream delivers it. */
function live(n: number): Snapshot {
  return apply(EMPTY, eventsUntil(DEMO_EVENTS, n));
}

/** Snapshot at `k`, written in one batch, as a replay start point. */
function snapshot(k: number): Snapshot {
  const events = eventsUntil(DEMO_EVENTS, k);
  return {
    projection: project(emptyProjection(DEMO_RUN), events),
    graph: replayGraph(DEMO_RUN, events),
  };
}

/** Replay state at `n`: snapshot at `k` plus the events `k + 1 … n`. */
function replayed(k: number, n: number): Snapshot {
  const after = DEMO_EVENTS.filter((e) => e.sequence > k && e.sequence <= n);
  return apply(snapshot(k), after);
}

function markup(events: readonly EventEnvelope[]): string {
  const { container } = render(
    <>
      <AgentExplorerView events={events} />
      <TimelineView events={events} />
    </>,
  );
  const html = container.innerHTML;
  cleanup();
  return html;
}

const POINTS = Object.values(MOMENTS);

afterEach(cleanup);

describe("deterministic replay of the demo run", () => {
  it.each(POINTS)("snapshot plus events equals live state at %i", (n) => {
    const expected = live(n);
    for (const k of [0, ...POINTS.filter((p) => p <= n)]) {
      const actual = replayed(k, n);
      expect(actual.projection).toEqual(expected.projection);
      expect(actual.graph).toEqual(expected.graph);
    }
  });

  it.each(POINTS)("the reconstructed run state matches live at %i", (n) => {
    const events = live(n).projection.events;
    expect(reconstruct(DEMO_RUN, DEMO_EVENTS, n)).toEqual(
      reconstruct(DEMO_RUN, events, null),
    );
    expect(replayGraph(DEMO_RUN, eventsUntil(DEMO_EVENTS, n))).toEqual(
      live(n).graph,
    );
  });

  it.each(POINTS)("the rendered views match live at %i", (n) => {
    expect(markup(eventsUntil(DEMO_EVENTS, n))).toBe(
      markup(live(n).projection.events),
    );
  });

  it("covers the whole run", () => {
    expect(POINTS.at(-1)).toBe(DEMO_EVENTS.length);
    expect(live(DEMO_EVENTS.length).projection.lastSequence).toBe(
      DEMO_EVENTS.length,
    );
  });
});
