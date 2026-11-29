import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { ReplayControl } from "./components/ReplayControl";
import { TimelineView } from "./components/Timeline";
import { DEMO_EVENTS, DEMO_RUN, MOMENTS, NODES } from "./fixtures/demoRun";
import { eventsUntil, reconstruct, replayGraph } from "./replay";

const at = (sequence: number | null) =>
  reconstruct(DEMO_RUN, DEMO_EVENTS, sequence);

describe("replay of the UI §9.1 example history", () => {
  it("00:00 problem read in: no agents, no goals", () => {
    const state = at(MOMENTS.problemRead);
    expect(state.timestamp).toBe("2026-11-29T10:00:00.000Z");
    expect(state.agents).toEqual([]);
    expect(state.openGoals).toEqual([]);
  });

  it("00:12 three strategies planned", () => {
    const methods = eventsUntil(DEMO_EVENTS, MOMENTS.strategies)
      .filter((e) => e.type === "strategy.selected")
      .map((e) => e.payload.method);
    expect(methods).toEqual(["induction", "telescoping", "direct"]);
  });

  it("00:25 agents run in parallel", () => {
    const state = at(MOMENTS.agentsStarted);
    expect(state.agents.map((a) => [a.agentId, a.status])).toEqual([
      ["planner", "RUNNING"],
      ["tactic", "RUNNING"],
    ]);
    expect(state.models).toEqual({
      planner: "claude-test",
      tactic: "claude-test",
    });
    expect(state.openGoals).toEqual([NODES.BASE, NODES.ROOT]);
  });

  it("00:42 the base case is formally verified", () => {
    const state = at(MOMENTS.baseVerified);
    expect(state.verifiedGoals).toEqual([NODES.BASE]);
    expect(state.openGoals).toEqual([NODES.ROOT]);
  });

  it("00:44 a new branch splits the induction step", () => {
    expect(at(MOMENTS.newBranch).openGoals).toEqual([NODES.ROOT, NODES.STEP]);
  });

  it("00:53 a verification error with a missing hypothesis", () => {
    const state = at(MOMENTS.verificationError);
    expect(state.failures.map((f) => f.sequence)).toEqual([14]);
    expect(state.hypotheses).toEqual(["Induktionsvoraussetzung fehlt"]);
    expect(state.openGoals).toContain(NODES.STEP);
  });

  it("01:05 the repair succeeds and the goal is formally checked", () => {
    const state = at(MOMENTS.repaired);
    expect(state.openGoals).toEqual([]);
    expect(state.verifiedGoals).toEqual([NODES.BASE, NODES.ROOT, NODES.STEP]);
    // Earlier errors stay part of the history.
    expect(state.failures).toHaveLength(1);
  });

  it("replays the full run to the live state", () => {
    expect(at(null)).toEqual(at(MOMENTS.repaired));
    expect(eventsUntil(DEMO_EVENTS, null)).toBe(DEMO_EVENTS);
  });

  it("is deterministic and never goes back in time", () => {
    for (let n = 0; n <= DEMO_EVENTS.length; n++) {
      expect(at(n)).toEqual(at(n));
      expect(at(n).sequence).toBe(n);
    }
  });

  it("verifies a node only with a verification result", () => {
    const forged = DEMO_EVENTS.slice(0, MOMENTS.agentsStarted).concat({
      ...DEMO_EVENTS[MOMENTS.baseVerified - 1]!,
      payload: { step_id: "s1" },
    });
    const withProposal = [
      ...forged.slice(0, -1),
      DEMO_EVENTS[MOMENTS.baseVerified - 2]!,
      forged.at(-1)!,
    ];
    const graph = replayGraph(DEMO_RUN, withProposal);
    expect(graph.graph.nodes?.[NODES.BASE]?.status).not.toBe("VERIFIED");
  });
});

function Harness() {
  const [atSequence, setAt] = useState<number | null>(null);
  return (
    <>
      <ReplayControl
        runId={DEMO_RUN}
        events={DEMO_EVENTS}
        at={atSequence}
        onSeek={setAt}
      />
      <TimelineView events={eventsUntil(DEMO_EVENTS, atSequence)} />
    </>
  );
}

describe("replay slider", () => {
  afterEach(cleanup);

  it("moves the timeline to a historical point and back to live", () => {
    render(<Harness />);
    expect(screen.getByText(/Live · Sequenz 20 von 20/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Zeitpunkt"), {
      target: { value: String(MOMENTS.baseVerified) },
    });
    expect(screen.getByText(/Historisch · Sequenz 10 von 20/)).toBeTruthy();
    expect(screen.getByText("10 von 10 Ereignissen")).toBeTruthy();
    expect(screen.getByLabelText("Rekonstruierter Zustand")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Live" }));
    expect(screen.getByText("20 von 20 Ereignissen")).toBeTruthy();
    expect(screen.queryByLabelText("Rekonstruierter Zustand")).toBeNull();
  });
});
