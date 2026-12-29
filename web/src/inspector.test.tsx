import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { NodeInspectorView } from "./components/NodeInspector";
import { nodeDetails, splitGoal, stateDiff } from "./inspector";
import { eventsUntil } from "./replay";
import { LOAD_HOOK_MS, loadKatex } from "./testViews";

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

beforeAll(() => loadKatex(), LOAD_HOOK_MS);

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

const ROOT_GOAL = "n : ℕ\n⊢ ∑ i in range n, (2 * i + 1) = n ^ 2";
const OTHER_GOAL = "m : ℕ\n⊢ m + 0 = m";

function state(goals: Record<string, string>) {
  return {
    goals: Object.entries(goals).map(([proof_node_id, goal]) => ({
      proof_node_id,
      goal,
    })),
  };
}

/** The step events of `stepped()` with the open goals recorded before and after the step. */
function recorded(
  before: Record<string, string>,
  after: Record<string, string>,
  verdict: "verified" | "rejected" = "verified",
): EventEnvelope[] {
  return stepped().map((e) => {
    if (e.type === "proof.step.proposed")
      return { ...e, payload: { ...e.payload, state_before: state(before) } };
    if (e.type !== "proof.step.verified") return e;
    const payload: Record<string, unknown> = {
      ...e.payload,
      state_after: state(after),
    };
    if (verdict === "verified") return { ...e, payload };
    delete payload.verification_result_id;
    return { ...e, type: "proof.step.rejected", payload };
  });
}

describe("stateDiff", () => {
  it("marks the expanded goal as closed and the subgoals as added", () => {
    const diff = stateDiff(stepped(), "step")!;
    expect(diff.expansionId).toBe("x1");
    expect([diff.expanded.nodeId, diff.expanded.change]).toEqual([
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
    expect([diff.expanded.change, diff.added.length]).toEqual(["CLOSED", 0]);
  });

  it("shows the open goals the step does not touch as unchanged", () => {
    const events = recorded(
      { root: ROOT_GOAL, other: OTHER_GOAL },
      { step: "x", base: "y", other: OTHER_GOAL },
    );
    const diff = stateDiff(events, "step")!;
    expect(diff.recorded).toBe(true);
    expect(diff.expanded.change).toBe("CLOSED");
    expect(diff.added.map((g) => g.nodeId)).toEqual(["step", "base"]);
    expect(diff.unchanged.map((g) => [g.nodeId, g.change])).toEqual([
      ["other", "UNCHANGED"],
    ]);
    const [other] = diff.unchanged;
    expect(other!.hypotheses).toEqual([{ text: "m : ℕ", change: "UNCHANGED" }]);
    expect(other!.target).toEqual({ text: "m + 0 = m", change: "UNCHANGED" });
  });

  it("does not call a goal unchanged whose text differs after the step", () => {
    const events = recorded(
      { root: ROOT_GOAL, other: OTHER_GOAL },
      { other: "m : ℕ\n⊢ m = m" },
    );
    expect(stateDiff(events, "x1")!.unchanged).toEqual([]);
  });

  it("keeps the expanded goal open when the step is rejected", () => {
    const state = { root: ROOT_GOAL, other: OTHER_GOAL };
    const diff = stateDiff(recorded(state, state, "rejected"), "x1")!;
    expect([diff.check, diff.expanded.change]).toEqual([
      "REJECTED",
      "UNCHANGED",
    ]);
    expect(diff.unchanged.map((g) => g.nodeId)).toEqual(["other"]);
  });

  it("takes state text and fingerprint of a step from the same events", () => {
    const diff = stateDiff(recorded({ root: ROOT_GOAL }, {}), "x1")!;
    expect([diff.fingerprintBefore, diff.fingerprintAfter]).toEqual([
      "fp-before",
      "fp-after",
    ]);
    expect([diff.recorded, diff.expanded.change, diff.unchanged]).toEqual([
      true,
      "CLOSED",
      [],
    ]);
  });

  it("reports no untouched goals without a state recorded on both sides", () => {
    const events = recorded({ root: ROOT_GOAL, other: OTHER_GOAL }, {});
    const noAfter = events.map((e) => {
      if (e.type !== "proof.step.verified") return e;
      const { state_after: _dropped, ...payload } = e.payload;
      return { ...e, payload };
    });
    const noBefore = events.map((e) => {
      if (e.type !== "proof.step.proposed") return e;
      const { state_before: _dropped, ...payload } = e.payload;
      return { ...e, payload };
    });
    for (const list of [stepped(), noAfter, noBefore]) {
      const diff = stateDiff(list, "x1")!;
      expect([diff.recorded, diff.unchanged]).toEqual([false, []]);
      expect(diff.expanded.change).toBe("CLOSED");
    }
  });

  it("ignores a recorded state that is malformed or lacks the expanded goal", () => {
    const lacking = recorded({ other: OTHER_GOAL }, { other: OTHER_GOAL });
    expect(stateDiff(lacking, "x1")!.recorded).toBe(false);
    const twice = recorded({ root: ROOT_GOAL }, {}).map((e) =>
      e.type === "proof.step.proposed"
        ? {
            ...e,
            payload: {
              ...e.payload,
              state_before: {
                goals: [
                  { proof_node_id: "root", goal: ROOT_GOAL },
                  { proof_node_id: "root", goal: ROOT_GOAL },
                ],
              },
            },
          }
        : e,
    );
    expect(stateDiff(twice, "x1")!.recorded).toBe(false);
  });

  it("does not take the state of another step", () => {
    const other = recorded({ root: ROOT_GOAL }, {}).map((e) =>
      e.type === "proof.step.verified"
        ? { ...e, payload: { ...e.payload, step_id: "s2" } }
        : e,
    );
    const diff = stateDiff(other, "x1")!;
    expect([diff.recorded, diff.check, diff.fingerprintAfter]).toEqual([
      false,
      "UNCHECKED",
      null,
    ]);
  });
});

describe("StateDiffView", () => {
  it("labels closed and added goals with sign and text", () => {
    render(<NodeInspectorView events={stepped()} nodeId="step" />);
    const diff = screen.getByRole("region", { name: "Proof State Diff" });
    expect(within(diff).getAllByText("− geschlossen")).toHaveLength(1);
    expect(within(diff).getAllByText("+ hinzugefügt")).toHaveLength(2);
    expect(within(diff).getByText(/: verifiziert/)).toBeTruthy();
    expect(within(diff).getByText("fp-after")).toBeTruthy();
  });

  it("lists the open goals the step does not touch as unchanged", () => {
    const events = recorded(
      { root: ROOT_GOAL, other: OTHER_GOAL },
      { step: "x", base: "y", other: OTHER_GOAL },
    );
    render(<NodeInspectorView events={events} nodeId="step" />);
    const diff = screen.getByRole("region", { name: "Proof State Diff" });
    expect(within(diff).getAllByText("= unverändert")).toHaveLength(1);
    expect(within(diff).getAllByText("− geschlossen")).toHaveLength(1);
    expect(within(diff).getByText("⊢ m + 0 = m")).toBeTruthy();
    expect(within(diff).queryByText(/nicht erfasst; weitere/)).toBeNull();
    expect(within(diff).getByText("fp-before")).toBeTruthy();
  });

  it("marks the goal of a rejected step as unchanged, not as closed", () => {
    const state = { root: ROOT_GOAL, other: OTHER_GOAL };
    render(
      <NodeInspectorView
        events={recorded(state, state, "rejected")}
        nodeId="x1"
      />,
    );
    const diff = screen.getByRole("region", { name: "Proof State Diff" });
    expect(within(diff).getAllByText("= unverändert")).toHaveLength(2);
    expect(within(diff).queryByText("− geschlossen")).toBeNull();
    expect(within(diff).getByText(/abgelehnt/)).toBeTruthy();
  });

  it("says when the open goals around the step are not recorded", () => {
    render(<NodeInspectorView events={stepped()} nodeId="step" />);
    const diff = screen.getByRole("region", { name: "Proof State Diff" });
    expect(within(diff).queryByText("= unverändert")).toBeNull();
    expect(within(diff).getByText(/weitere offene Ziele fehlen/)).toBeTruthy();
  });

  it("explains that the root goal has no step", () => {
    render(<NodeInspectorView events={stepped()} nodeId="root" />);
    expect(screen.getByText(/kein Proof State Diff/)).toBeTruthy();
  });
});
