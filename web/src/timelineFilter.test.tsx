import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { TimelineView } from "./components/Timeline";
import {
  EMPTY_FILTER,
  filterEvents,
  filterOptions,
  type TimelineFilter,
} from "./timelineFilter";

function envelope(
  sequence: number,
  type: string,
  payload: Record<string, unknown> = {},
  extra: Partial<EventEnvelope> = {},
): EventEnvelope {
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: `2026-11-29T12:0${sequence}:00Z`,
    type,
    schema_version: 1,
    run_id: "run-1",
    trace_id: "t",
    payload,
    ...extra,
  };
}

const EVENTS: readonly EventEnvelope[] = [
  envelope(
    1,
    "agent.started",
    { agent_id: "a", model: "claude-x" },
    {
      agent_id: "a",
    },
  ),
  envelope(
    2,
    "agent.started",
    { agent_id: "b", model: "claude-y" },
    {
      agent_id: "b",
    },
  ),
  envelope(3, "strategy.selected", { method: "induction" }, { agent_id: "a" }),
  envelope(
    4,
    "proof.step.proposed",
    { step_id: "s1" },
    {
      agent_id: "a",
      proof_node_id: "N1",
    },
  ),
  envelope(
    5,
    "proof.step.rejected",
    {
      step_id: "s1",
      failure_code: "TYPE_MISMATCH",
    },
    { agent_id: "a", proof_node_id: "N1" },
  ),
  envelope(
    6,
    "proof.step.verified",
    {
      step_id: "s2",
      verification_result_id: "vr1",
    },
    { agent_id: "b", proof_node_id: "N2" },
  ),
  envelope(
    7,
    "proof.step.verified",
    { step_id: "s3" },
    {
      agent_id: "b",
      proof_node_id: "N3",
    },
  ),
];

const ids = (filter: Partial<TimelineFilter>) =>
  filterEvents(EVENTS, { ...EMPTY_FILTER, ...filter }).map((e) => e.sequence);

describe("timeline filter", () => {
  it("keeps everything without filters", () => {
    expect(ids({})).toEqual([1, 2, 3, 4, 5, 6, 7]);
  });

  it.each<[Partial<TimelineFilter>, number[]]>([
    [{ agentId: "b" }, [2, 6, 7]],
    [{ type: "proof.step.rejected" }, [5]],
    [{ proofNode: "N1" }, [4, 5]],
    [{ from: "2026-11-29T12:05", to: "2026-11-29T12:06" }, [5, 6]],
    [{ verification: "OPEN" }, [4]],
    [{ verification: "REJECTED" }, [5]],
    [{ method: "induction" }, [3]],
    [{ model: "claude-y" }, [2, 6, 7]],
    [{ failureCode: "TYPE_MISMATCH" }, [5]],
    [{ text: "induction" }, [3]],
  ])("filters by %j", (filter, expected) => {
    // Timestamps are UTC; shift datetime-local bounds to local time for the test.
    const local = (v: string | undefined) => {
      if (!v) return v;
      const d = new Date(`${v}:00Z`);
      const off = d.getTimezoneOffset() * 60_000;
      return new Date(d.getTime() - off).toISOString().slice(0, 16);
    };
    const f = { ...filter };
    if (f.from) f.from = local(f.from) ?? "";
    if (f.to) f.to = local(f.to) ?? "";
    expect(ids(f)).toEqual(expected);
  });

  it("does not count a verified step without verification result as VERIFIED", () => {
    expect(ids({ verification: "VERIFIED" })).toEqual([6]);
  });

  it("filters by severity", () => {
    expect(ids({ severity: "error" })).toContain(5);
    expect(ids({ severity: "error" })).not.toContain(1);
  });

  it("combines filters with AND", () => {
    expect(ids({ agentId: "a", proofNode: "N1", model: "claude-x" })).toEqual([
      4, 5,
    ]);
    expect(
      ids({
        agentId: "a",
        type: "proof.step.rejected",
        severity: "error",
        proofNode: "N1",
        verification: "REJECTED",
        model: "claude-x",
        failureCode: "TYPE_MISMATCH",
        text: "s1",
      }),
    ).toEqual([5]);
    expect(ids({ agentId: "b", method: "induction" })).toEqual([]);
  });

  it("offers the values present in the events", () => {
    const options = filterOptions(EVENTS);
    expect(options.agentId).toEqual(["a", "b"]);
    expect(options.model).toEqual(["claude-x", "claude-y"]);
    expect(options.proofNode).toEqual(["N1", "N2", "N3"]);
    expect(options.failureCode).toEqual(["TYPE_MISMATCH"]);
  });
});

describe("timeline filter bar", () => {
  afterEach(cleanup);

  it("filters the list and resets", () => {
    render(<TimelineView events={EVENTS} />);
    expect(screen.getByText("7 von 7 Ereignissen")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Agent"), {
      target: { value: "b" },
    });
    expect(screen.getByText("3 von 7 Ereignissen")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Suche"), {
      target: { value: "nichts-passt" },
    });
    expect(screen.getByText("Keine Ereignisse für diese Filter.")).toBeTruthy();
    fireEvent.click(screen.getByText("Filter zurücksetzen"));
    expect(screen.getByText("7 von 7 Ereignissen")).toBeTruthy();
  });

  it("folds the filters and names how many are active (F-19.15)", () => {
    render(<TimelineView events={EVENTS} />);
    const summary = screen.getByText("Filter");
    const details = summary.closest("details")!;
    expect(details.open).toBe(false);
    fireEvent.click(summary);
    expect(details.open).toBe(true);
    fireEvent.change(screen.getByLabelText("Agent"), {
      target: { value: "b" },
    });
    fireEvent.click(screen.getByText("Filter (1 aktiv)"));
    expect(details.open).toBe(false);
    expect(screen.getByText("3 von 7 Ereignissen")).toBeTruthy();
  });

  it("keeps the controls in place when the list is empty (F-19.15)", () => {
    const controls = <input aria-label="Zeitpunkt" />;
    const view = render(<TimelineView events={EVENTS} controls={controls} />);
    const slider = screen.getByLabelText("Zeitpunkt");
    view.rerender(<TimelineView events={[]} controls={controls} />);
    expect(screen.getByLabelText("Zeitpunkt")).toBe(slider);
    view.rerender(<TimelineView events={EVENTS} controls={controls} />);
    expect(screen.getByLabelText("Zeitpunkt")).toBe(slider);
  });
});
