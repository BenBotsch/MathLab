import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { NodeInspectorView } from "./components/NodeInspector";
import { alternatives } from "./inspector";

let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-12-08T12:00:00Z",
    type,
    schema_version: 1,
    run_id: "run-1",
    trace_id: "t",
    payload,
  };
}

function expansion(id: string, kind: string, action: string, step: string) {
  return envelope("proof.expansion.created", {
    expansion_id: id,
    goal_node_id: "root",
    action_kind: kind,
    action,
    step_id: step,
  });
}

function events(): EventEnvelope[] {
  sequence = 0;
  return [
    envelope("proof.goal.created", { proof_node_id: "root", goal: "⊢ p" }),
    expansion("x1", "INDUCTION", "induction n", "s1"),
    expansion("x2", "SIMP", "simp", "s2"),
    expansion("x3", "OMEGA", "omega", "s3"),
    expansion("x4", "RING", "ring", "s4"),
    envelope("proof.step.verified", {
      step_id: "s1",
      verification_result_id: "vr1",
    }),
    envelope("proof.step.rejected", { step_id: "s2" }),
    // A claimed verification without a verifier result does not count.
    envelope("proof.step.verified", { step_id: "s3" }),
  ];
}

afterEach(cleanup);

describe("alternatives", () => {
  it("separates the expansions of a goal by verification status", () => {
    const groups = alternatives(events(), "root");
    expect(groups.VERIFIED.map((a) => a.expansionId)).toEqual(["x1"]);
    expect(groups.REJECTED.map((a) => a.expansionId)).toEqual(["x2"]);
    expect(groups.UNCHECKED.map((a) => a.expansionId)).toEqual(["x3", "x4"]);
    expect(groups.VERIFIED[0]).toMatchObject({
      method: "INDUCTION",
      tactic: "induction n",
      sequence: 2,
    });
  });

  it("shows the other expansions of the same goal for an expansion", () => {
    const groups = alternatives(events(), "x2");
    expect(groups.REJECTED).toEqual([]);
    expect(groups.VERIFIED.map((a) => a.expansionId)).toEqual(["x1"]);
    expect(groups.UNCHECKED.map((a) => a.expansionId)).toEqual(["x3", "x4"]);
  });

  it("finds none for an unknown node", () => {
    const groups = alternatives(events(), "nope");
    expect([
      ...groups.VERIFIED,
      ...groups.REJECTED,
      ...groups.UNCHECKED,
    ]).toEqual([]);
  });

  it("renders the groups separately in the inspector", () => {
    render(<NodeInspectorView events={events()} nodeId="root" />);
    const section = screen.getByRole("region", { name: "Alternativen" });
    const verified = within(section).getByRole("group", {
      name: "Verifiziert",
    });
    expect(verified.textContent).toContain("induction n");
    const rejected = within(section).getByRole("group", { name: "Abgelehnt" });
    expect(rejected.textContent).toContain("simp");
    const open = within(section).getByRole("group", { name: "Nicht geprüft" });
    expect(open.textContent).toContain("omega");
    expect(within(verified).queryByText("omega")).toBeNull();
  });

  it("says so when there are no alternatives", () => {
    sequence = 0;
    const only = [
      envelope("proof.goal.created", { proof_node_id: "root", goal: "⊢ p" }),
    ];
    render(<NodeInspectorView events={only} nodeId="root" />);
    expect(
      screen.getByText("Keine alternativen Fortsetzungen bekannt."),
    ).toBeTruthy();
  });
});
