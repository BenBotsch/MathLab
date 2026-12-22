import { describe, expect, it } from "vitest";
import type { EventEnvelope, RunDetail } from "./api";
import {
  initialState,
  loadProjection,
  project,
  reduce,
  emptyProjection,
  type ClientAction,
  type ClientState,
  type InteractionAction,
  type ReplayAction,
  type ViewAction,
} from "./state";

const RUN = "00000000-0000-4000-8000-000000000001";

function envelope(
  sequence: number,
  type: string,
  payload: Record<string, unknown> = {},
  runId = RUN,
): EventEnvelope {
  return {
    event_id: `00000000-0000-4000-8000-${String(sequence).padStart(12, "0")}`,
    sequence,
    timestamp: "2026-11-29T12:00:00Z",
    type,
    schema_version: 1,
    run_id: runId,
    trace_id: "00000000-0000-4000-8000-0000000000ff",
    payload,
  };
}

/** A finished run: one rejected and one verified step. */
const HISTORY: EventEnvelope[] = [
  envelope(1, "run.created"),
  envelope(2, "proof.step.proposed", { step_id: "s1" }),
  envelope(3, "proof.step.rejected", { step_id: "s1" }),
  envelope(4, "proof.step.proposed", { step_id: "s2" }),
  envelope(5, "proof.step.verified", { step_id: "s2" }),
  envelope(6, "run.completed", { final_status: "COMPLETED" }),
];

const CLIENT_ACTIONS: (ViewAction | InteractionAction | ReplayAction)[] = [
  { kind: "view/select-run", runId: RUN },
  { kind: "view/select-node", nodeId: "P" },
  { kind: "view/zoom", zoom: 2 },
  { kind: "view/filters", filters: ["VERIFIED"] },
  { kind: "view/panel-width", panel: "inspector", width: 400 },
  { kind: "interaction/open-dialog", dialog: "stop" },
  {
    kind: "interaction/request-command",
    command: { runId: RUN, type: "run.stop" },
  },
  { kind: "interaction/settle-command" },
  { kind: "interaction/close-dialog" },
  { kind: "replay/seek", sequence: 3, snapshotVersion: 1 },
  { kind: "replay/live" },
];

function live(): ClientState {
  let state = reduce(initialState, { kind: "projection/reset", runId: RUN });
  state = reduce(state, {
    kind: "projection/events",
    events: HISTORY.slice(0, 4),
  });
  return state;
}

describe("verification status", () => {
  it("comes only from server events", () => {
    const projection = project(emptyProjection(RUN), HISTORY);
    expect(projection.steps).toEqual({ s1: "REJECTED", s2: "VERIFIED" });
    expect(projection.lastSequence).toBe(6);
  });

  it("cannot be set by view, interaction or replay actions", () => {
    const before = live();
    expect(before.projection.steps).toEqual({ s1: "REJECTED", s2: "OPEN" });
    let state = before;
    for (const action of CLIENT_ACTIONS) {
      state = reduce(state, action);
      expect(state.server).toBe(before.server);
      expect(state.projection).toBe(before.projection);
    }
    // Client slices carry no field that could hold a verification status.
    const statuses = new Set(["VERIFIED", "OPEN", "REJECTED"]);
    const values = JSON.stringify([
      state.view,
      state.interaction,
      state.replay,
    ]);
    for (const status of statuses) {
      expect(values).not.toContain(`"verification_status":"${status}"`);
    }
  });

  it("is not part of any client action type", () => {
    const forged: ClientAction = {
      kind: "view/select-run",
      runId: RUN,
      // @ts-expect-error a view action cannot carry a verification status
      steps: { s2: "VERIFIED" },
    };
    // @ts-expect-error there is no client action that sets a status
    const direct: ClientAction = { kind: "view/verify", stepId: "s2" };
    expect(reduce(live(), forged).projection.steps["s2"]).toBe("OPEN");
    expect(() => reduce(live(), direct)).not.toThrow();
    expect(reduce(live(), direct).projection.steps["s2"]).toBe("OPEN");
  });

  it("is not downgraded by a repeated proposal", () => {
    const projection = project(emptyProjection(RUN), [
      ...HISTORY.slice(0, 5),
      envelope(6, "proof.step.proposed", { step_id: "s2" }),
    ]);
    expect(projection.steps["s2"]).toBe("VERIFIED");
  });
});

describe("event projection", () => {
  it("ignores repeated events and events of other runs", () => {
    const once = project(emptyProjection(RUN), HISTORY.slice(0, 3));
    const again = project(once, [
      ...HISTORY.slice(0, 3),
      envelope(4, "run.paused", {}, "other"),
    ]);
    expect(again).toBe(once);
  });

  it("stops at a gap until the missing events arrive", () => {
    const gapped = project(emptyProjection(RUN), [HISTORY[0]!, HISTORY[2]!]);
    expect(gapped.lastSequence).toBe(1);
    expect(gapped.gapAfter).toBe(1);
    const filled = project(gapped, HISTORY.slice(1));
    expect(filled.gapAfter).toBeNull();
    expect(filled.lastSequence).toBe(6);
  });

  it("keeps server state apart from the projection", () => {
    const detail = { run_id: RUN, status: "COMPLETED" } as RunDetail;
    const before = live();
    const state = reduce(before, { kind: "server/run-loaded", detail });
    expect(state.server.runs[RUN]).toBe(detail);
    expect(state.projection).toBe(before.projection);
  });
});

describe("client restart", () => {
  function server(events: EventEnvelope[]): {
    fetchFn: typeof fetch;
    urls: string[];
  } {
    const urls: string[] = [];
    const fetchFn: typeof fetch = async (input) => {
      const url = new URL(String(input), "http://localhost");
      urls.push(url.pathname + url.search);
      const after = Number(url.searchParams.get("after"));
      const limit = Number(url.searchParams.get("limit"));
      const page = events.filter((e) => e.sequence > after).slice(0, limit);
      return new Response(JSON.stringify(page), {
        headers: { "Content-Type": "application/json" },
      });
    };
    return { fetchFn, urls };
  }

  it("loses no completed event", async () => {
    // The live client saw the whole run through the stream ...
    const seen = reduce(
      reduce(initialState, { kind: "projection/reset", runId: RUN }),
      { kind: "projection/events", events: HISTORY },
    ).projection;
    // ... then restarts with empty state and rebuilds from the server, two events per page.
    const { fetchFn, urls } = server(HISTORY);
    const rebuilt = await loadProjection(RUN, fetchFn, 2);
    expect(rebuilt).toEqual(seen);
    expect(urls[0]).toBe(`/api/v1/runs/${RUN}/events?after=0&limit=2`);
    expect(urls.at(-1)).toBe(`/api/v1/runs/${RUN}/events?after=6&limit=2`);
  });

  it("resumes the stream after the rebuilt sequence", async () => {
    const { fetchFn } = server(HISTORY.slice(0, 4));
    const rebuilt = await loadProjection(RUN, fetchFn);
    expect(rebuilt.lastSequence).toBe(4);
    const resumed = project(rebuilt, HISTORY.slice(3));
    expect(resumed.events.map((e) => e.sequence)).toEqual([1, 2, 3, 4, 5, 6]);
  });
});

describe("selection", () => {
  it("keeps the selected node until another run is selected", () => {
    const run = reduce(initialState, { kind: "view/select-run", runId: RUN });
    const node = reduce(run, { kind: "view/select-node", nodeId: "P" });
    expect(node.view.selectedNodeId).toBe("P");
    expect(reduce(node, { kind: "view/select-run", runId: RUN })).toBe(node);
    const other = reduce(node, { kind: "view/select-run", runId: "other" });
    expect(other.view).toMatchObject({
      selectedRunId: "other",
      selectedNodeId: null,
    });
    expect(other.projection).toBe(node.projection);

    // A replay point of one run must not cut off another (F-15.24).
    const replaying = reduce(node, { kind: "replay/seek", sequence: 3 });
    expect(
      reduce(replaying, { kind: "view/select-run", runId: "other" }).replay,
    ).toEqual({ atSequence: null, snapshotVersion: null });
  });
});

describe("server state of the components (F-15.15)", () => {
  const detail = { run_id: RUN, status: "RUNNING" } as RunDetail;

  it("keeps the run list and its error in the server slice", () => {
    const loaded = reduce(initialState, {
      kind: "server/runs-loaded",
      runs: [{ run_id: RUN, status: "RUNNING", last_sequence: 3 }],
    });
    expect(loaded.server.runList).toHaveLength(1);
    expect(loaded.view).toBe(initialState.view);
    const failed = reduce(initialState, {
      kind: "server/runs-failed",
      message: "UNAVAILABLE: down",
    });
    expect(failed.server.runListError).toBe("UNAVAILABLE: down");
    expect(failed.server.runList).toBeNull();
  });

  it("clears a run error with the next successful answer", () => {
    const failed = reduce(initialState, {
      kind: "server/run-failed",
      runId: RUN,
      message: "NOT_FOUND: x",
    });
    expect(failed.server.runErrors[RUN]).toBe("NOT_FOUND: x");
    const loaded = reduce(failed, { kind: "server/run-loaded", detail });
    expect(loaded.server.runErrors[RUN]).toBeUndefined();
    expect(loaded.server.runs[RUN]).toBe(detail);
  });

  it("toggles compared runs in the view slice only", () => {
    const one = reduce(initialState, {
      kind: "view/toggle-compared",
      runId: "a",
    });
    const two = reduce(one, { kind: "view/toggle-compared", runId: "b" });
    expect(two.view.comparedRunIds).toEqual(["a", "b"]);
    expect(two.server).toBe(initialState.server);
    const back = reduce(two, { kind: "view/toggle-compared", runId: "a" });
    expect(back.view.comparedRunIds).toEqual(["b"]);
  });
});

describe("detail level (F-15.08)", () => {
  it("changes only the level and keeps selection and filters", () => {
    const before = reduce(
      reduce(reduce(initialState, { kind: "view/select-run", runId: RUN }), {
        kind: "view/select-node",
        nodeId: "n1",
      }),
      { kind: "view/filters", filters: ["method:induction"] },
    );
    const after = reduce(before, {
      kind: "view/detail-level",
      level: "inspect",
    });
    expect(after.view).toEqual({ ...before.view, detailLevel: "inspect" });
    expect(after.server).toBe(before.server);
    expect(after.projection).toBe(before.projection);
  });
});
