import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { NodeInspectorView } from "./components/NodeInspector";
import { nodeDetails, splitGoal, stateDiff } from "./inspector";
import { eventsUntil } from "./replay";

let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: `2026-11-29T12:00:${String(sequence).padStart(2, "0")}Z`,
    type,
    schema_version: 1,
    run_id: "run-1",
    trace_id: "t",
    payload,
  };
}

function graph(): EventEnvelope[] {
  sequence = 0;
  return [
    envelope("run.created", {
      title: "g08",
      lean_code: "theorem odd_sum",
      latex: "\\text{from the run}",
    }),
    envelope("proof.goal.created", {
      proof_node_id: "root",
      goal: "n : ℕ\n⊢ ∑ i in range n, (2 * i + 1) = n ^ 2",
      latex: "\\sum_{i<n} (2i+1) = n^2",
    }),
    envelope("proof.expansion.created", {
      expansion_id: "x1",
      goal_node_id: "root",
      action_kind: "INDUCTION",
      action: "induction n with n ih",
      step_id: "s1",
    }),
    envelope("proof.goal.created", {
      proof_node_id: "step",
      goal: "n : ℕ\nih : P n\n⊢ P (n + 1)",
      parent_node_id: "x1",
    }),
  ];
}

afterEach(cleanup);

describe("nodeDetails", () => {
  it("takes LaTeX and Lean goal from the same node and the same event", () => {
    const root = nodeDetails(graph(), "root")!;
    expect(root.sequence).toBe(2);
    expect(root.latex).toBe("\\sum_{i<n} (2i+1) = n^2");
    expect(root.lean).toContain("∑ i in range n");
    expect(root.hypotheses).toEqual(["n : ℕ"]);
    expect(root.method).toBeNull();
  });

  it("never borrows LaTeX from another node or from run.created", () => {
    const step = nodeDetails(graph(), "step")!;
    expect(step.latex).toBeNull();
    expect(step.sequence).toBe(4);
    expect(step.hypotheses).toEqual(["n : ℕ", "ih : P n"]);
    expect(step.target).toBe("P (n + 1)");
    expect([step.method, step.tactic]).toEqual([
      "INDUCTION",
      "induction n with n ih",
    ]);
  });

  it("keeps the first version when a node id is created again", () => {
    const events = [
      ...graph(),
      envelope("proof.goal.created", {
        proof_node_id: "root",
        goal: "⊢ False",
        latex: "\\bot",
      }),
    ];
    const root = nodeDetails(events, "root")!;
    expect([root.sequence, root.latex, root.target]).toEqual([
      2,
      "\\sum_{i<n} (2i+1) = n^2",
      "∑ i in range n, (2 * i + 1) = n ^ 2",
    ]);
  });

  it("shows an expansion with the goal it expands", () => {
    const x = nodeDetails(graph(), "x1")!;
    expect([x.kind, x.sequence, x.method]).toEqual([
      "EXPANSION",
      2,
      "INDUCTION",
    ]);
  });

  it("knows no node before the event that creates it", () => {
    expect(nodeDetails(eventsUntil(graph(), 3), "step")).toBeNull();
    expect(nodeDetails(graph(), "unknown")).toBeNull();
  });

  it("splits a goal without turnstile into target only", () => {
    expect(splitGoal("  a = a ")).toEqual({ hypotheses: [], target: "a = a" });
  });
});

describe("NodeInspectorView", () => {
  it("renders the LaTeX with KaTeX next to the Lean statement and method", () => {
    render(<NodeInspectorView events={graph()} nodeId="step" />);
    expect(screen.getByText(/Keine LaTeX-Fassung/)).toBeTruthy();
    const lean = screen.getByRole("region", { name: "Lean-Aussage" });
    expect(within(lean).getByText("ih : P n")).toBeTruthy();
    expect(within(lean).getByText("⊢ P (n + 1)")).toBeTruthy();
    const method = screen.getByRole("region", { name: "Methode" });
    expect(within(method).getByText("INDUCTION")).toBeTruthy();
    expect(within(method).getByText("induction n with n ih")).toBeTruthy();
  });

  it("marks the version both statements come from", () => {
    const { container } = render(
      <NodeInspectorView events={graph()} nodeId="root" />,
    );
    const latex = screen.getByTestId("inspector-latex");
    expect(latex.querySelector(".katex")).not.toBeNull();
    expect(
      container.querySelector(".node-inspector")?.getAttribute("data-version"),
    ).toBe("2");
    expect(screen.getByText(/Ereignis #2/)).toBeTruthy();
  });

  it("shows invalid LaTeX as a KaTeX error and escapes markup", () => {
    sequence = 10;
    const events = [
      envelope("proof.goal.created", {
        proof_node_id: "bad",
        goal: "⊢ True",
        latex: "\\frac{<img src=x onerror=alert(1)>",
      }),
    ];
    render(<NodeInspectorView events={events} nodeId="bad" />);
    const latex = screen.getByTestId("inspector-latex");
    expect(latex.querySelector("img")).toBeNull();
    expect(latex.querySelector(".katex-error")).not.toBeNull();
  });
});

function stepped(): EventEnvelope[] {
  return [
    ...graph(),
    envelope("proof.goal.created", {
      proof_node_id: "base",
      goal: "⊢ ∑ i in range 0, (2 * i + 1) = 0 ^ 2",
      parent_node_id: "x1",
    }),
    envelope("proof.step.proposed", {
      step_id: "s1",
      tactic: "induction n with n ih",
      state_before_fingerprint: "fp-before",
    }),
    envelope("proof.step.verified", {
      step_id: "s1",
      verification_result_id: "vr1",
      state_after_fingerprint: "fp-after",
    }),
  ];
}

describe("stateDiff", () => {
  it("marks the expanded goal as closed and the subgoals as added", () => {
    const diff = stateDiff(stepped(), "step")!;
    expect(diff.expansionId).toBe("x1");
    expect([diff.closed.nodeId, diff.closed.change]).toEqual([
      "root",
      "CLOSED",
    ]);
    expect(diff.added.map((g) => [g.nodeId, g.change])).toEqual([
      ["step", "ADDED"],
      ["base", "ADDED"],
    ]);
  });

  it("marks only new hypotheses and a changed target as added lines", () => {
    const [step] = stateDiff(stepped(), "x1")!.added;
    expect(step!.hypotheses).toEqual([
      { text: "n : ℕ", change: "UNCHANGED" },
      { text: "ih : P n", change: "ADDED" },
    ]);
    expect(step!.target.change).toBe("ADDED");
  });

  it("reports the check and fingerprints of the step only from checker events", () => {
    const diff = stateDiff(stepped(), "step")!;
    expect([diff.check, diff.fingerprintBefore, diff.fingerprintAfter]).toEqual(
      ["VERIFIED", "fp-before", "fp-after"],
    );
    const claimed = stepped().map((e) =>
      e.type === "proof.step.verified"
        ? { ...e, payload: { step_id: "s1" } }
        : e,
    );
    expect(stateDiff(claimed, "step")!.check).toBe("UNCHECKED");
    expect(stateDiff(graph(), "step")!.check).toBe("UNCHECKED");
  });

  it("has no diff for the root goal and follows the replay position", () => {
    expect(stateDiff(stepped(), "root")).toBeNull();
    expect(stateDiff(eventsUntil(stepped(), 4), "x1")!.added).toHaveLength(1);
  });

  it("closes a goal without new goals when the step opens none", () => {
    sequence = 20;
    const events = [
      envelope("proof.goal.created", { proof_node_id: "g", goal: "⊢ 1 = 1" }),
      envelope("proof.expansion.created", {
        expansion_id: "rfl",
        goal_node_id: "g",
        action_kind: "TACTIC",
        action: "rfl",
      }),
    ];
    const diff = stateDiff(events, "rfl")!;
    expect([diff.closed.change, diff.added.length]).toEqual(["CLOSED", 0]);
  });
});

describe("StateDiffView", () => {
  it("labels closed and added goals with sign and text", () => {
    render(<NodeInspectorView events={stepped()} nodeId="step" />);
    const diff = screen.getByRole("region", { name: "Proof State Diff" });
    expect(within(diff).getAllByText("− geschlossen")).toHaveLength(1);
    expect(within(diff).getAllByText("+ hinzugefügt")).toHaveLength(2);
    expect(within(diff).getByText(/vom Prüfer bestätigt/)).toBeTruthy();
    expect(within(diff).getByText("fp-after")).toBeTruthy();
  });

  it("explains that the root goal has no step", () => {
    render(<NodeInspectorView events={stepped()} nodeId="root" />);
    expect(screen.getByText(/kein Proof State Diff/)).toBeTruthy();
  });
});
