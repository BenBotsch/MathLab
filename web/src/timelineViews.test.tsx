import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { TimelineView } from "./components/Timeline";
import { chronological } from "./timeline";
import { laneOf, lanes, TIMELINE_VIEWS } from "./timelineViews";

afterEach(cleanup);

let sequence = 0;
function envelope(
  type: string,
  payload: Record<string, unknown>,
  agentId: string | null,
  second: number,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: `2026-12-01T12:00:${String(second).padStart(2, "0")}Z`,
    type,
    schema_version: 1,
    run_id: "r",
    trace_id: "t",
    payload,
    agent_id: agentId,
    proof_node_id: null,
  };
}

// Deliberately out of time order, so lanes must sort like the chronological view.
const EVENTS: EventEnvelope[] = [
  envelope("agent.tool.called", { tool: "lean_check", call_id: "c1" }, "a", 9),
  envelope("agent.started", { agent_id: "a", branch_id: "b1" }, "a", 1),
  envelope(
    "proof.step.verified",
    { step_id: "s", verification_result_id: "v" },
    "a",
    5,
  ),
  envelope("proof.step.rejected", { step_id: "t", failure_code: "X" }, "b", 4),
  envelope("symbolic.calculation.completed", { operation: "simplify" }, "b", 3),
  envelope(
    "simulation.sample.received",
    { sample_index: 1, branch_id: "b2" },
    null,
    2,
  ),
  envelope("agent.tool.called", { tool: "z3", call_id: "c2" }, "b", 7),
  envelope("agent.tool.called", { tool: "oeis_lookup", call_id: "c3" }, "b", 8),
  envelope("budget.updated", { branch_id: "b1" }, null, 6),
];

describe("timeline views", () => {
  it("every lane equals the chronological view filtered to it", () => {
    const all = chronological(EVENTS);
    for (const [view] of TIMELINE_VIEWS)
      for (const lane of lanes(view, all))
        expect(lane.events).toEqual(
          all.filter((e) => laneOf(view, e) === lane.key),
        );
  });

  it("groups by agent, branch, verification and tool family", () => {
    const keys = (view: Parameters<typeof lanes>[0]) =>
      lanes(view, chronological(EVENTS)).map((l) => l.key);
    expect(keys("chronological")).toEqual(["Alle"]);
    expect(keys("agent")).toEqual(["a", "b"]);
    expect(keys("branch")).toEqual(["b1", "b2"]);
    expect(keys("verification")).toEqual(["Abgelehnt", "Verifiziert"]);
    expect(new Set(keys("tool"))).toEqual(
      new Set(["Lean", "SMT", "CAS", "Simulation", "Datenbank"]),
    );
  });

  it("shows swimlanes and keeps the filter bar applied", () => {
    render(<TimelineView events={EVENTS} />);
    fireEvent.change(screen.getByLabelText("Ansicht"), {
      target: { value: "agent" },
    });
    const laneA = screen.getByRole("region", { name: "Spur a" });
    expect(within(laneA).getAllByText(/^agent\.|^proof\./)).toHaveLength(3);
    fireEvent.change(screen.getByLabelText("Agent"), {
      target: { value: "b" },
    });
    expect(screen.queryByRole("region", { name: "Spur a" })).toBeNull();
    expect(screen.getByRole("region", { name: "Spur b" })).toBeTruthy();
  });
});
