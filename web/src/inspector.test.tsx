import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { NodeInspectorView } from "./components/NodeInspector";
import { nodeDetails, splitGoal } from "./inspector";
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
    expect(screen.getByText("INDUCTION")).toBeTruthy();
    expect(screen.getByText("induction n with n ih")).toBeTruthy();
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
