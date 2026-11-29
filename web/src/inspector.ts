// Viewmodel of the detail inspector for one proof node (UI §7.1 points 1 to 3; F-17.01).
//
// Statement, Lean goal and method of a node are read from the events that created it. LaTeX and
// Lean text come from the same `proof.goal.created` event, so both belong to the same node and the
// same version (ADR-0008). A node without its own `latex` shows only the Lean goal; the LaTeX of
// another node or of `run.created` is never borrowed.

import type { EventEnvelope } from "./api";

export interface NodeDetails {
  readonly nodeId: string;
  readonly kind: "GOAL" | "EXPANSION";
  /** Sequence of the event that created the node: the version both statements come from. */
  readonly sequence: number;
  /** Lean goal text of the node; for an expansion the goal it expands. */
  readonly lean: string;
  /** Hypotheses of the Lean goal, the lines before `⊢`. */
  readonly hypotheses: readonly string[];
  /** Target of the Lean goal, the text after `⊢` (or the whole goal). */
  readonly target: string;
  /** LaTeX of the same event, or `null` if the event carries none. */
  readonly latex: string | null;
  /** Action kind of the expansion that created this goal, or of this expansion. */
  readonly method: string | null;
  /** Tactic or action of that expansion. */
  readonly tactic: string | null;
}

function text(payload: Record<string, unknown>, key: string): string | null {
  const value = payload[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** Split a Lean goal into hypotheses and target at the turnstile `⊢`. */
export function splitGoal(goal: string): {
  hypotheses: string[];
  target: string;
} {
  const at = goal.lastIndexOf("⊢");
  if (at === -1) return { hypotheses: [], target: goal.trim() };
  const hypotheses = goal
    .slice(0, at)
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  return { hypotheses, target: goal.slice(at + 1).trim() };
}

interface Goal {
  readonly sequence: number;
  readonly goal: string;
  readonly latex: string | null;
  readonly parent: string | null;
}

interface Expansion {
  readonly sequence: number;
  readonly goalNode: string;
  readonly kind: string | null;
  readonly action: string;
}

/**
 * Details of `nodeId` after `events`, or `null` if no event created it. The first creating event
 * wins, as in the proof graph (`buildProofGraph`); events are in sequence order.
 */
export function nodeDetails(
  events: readonly EventEnvelope[],
  nodeId: string,
): NodeDetails | null {
  const goals = new Map<string, Goal>();
  const expansions = new Map<string, Expansion>();
  for (const { type, payload, sequence } of events) {
    if (type === "proof.goal.created") {
      const id = text(payload, "proof_node_id");
      const goal = text(payload, "goal");
      if (id === null || goal === null || goals.has(id)) continue;
      goals.set(id, {
        sequence,
        goal,
        latex: text(payload, "latex"),
        parent: text(payload, "parent_node_id"),
      });
    } else if (type === "proof.expansion.created") {
      const id = text(payload, "expansion_id");
      const goalNode = text(payload, "goal_node_id");
      const action = text(payload, "action");
      if (id === null || goalNode === null || action === null) continue;
      if (expansions.has(id)) continue;
      expansions.set(id, {
        sequence,
        goalNode,
        kind: text(payload, "action_kind"),
        action,
      });
    }
  }
  const goal = goals.get(nodeId);
  if (goal) {
    const via = goal.parent === null ? undefined : expansions.get(goal.parent);
    return {
      nodeId,
      kind: "GOAL",
      sequence: goal.sequence,
      lean: goal.goal,
      ...splitGoal(goal.goal),
      latex: goal.latex,
      method: via?.kind ?? null,
      tactic: via?.action ?? null,
    };
  }
  const expansion = expansions.get(nodeId);
  const expanded = expansion && goals.get(expansion.goalNode);
  if (!expansion || !expanded) return null;
  return {
    nodeId,
    kind: "EXPANSION",
    sequence: expanded.sequence,
    lean: expanded.goal,
    ...splitGoal(expanded.goal),
    latex: expanded.latex,
    method: expansion.kind,
    tactic: expansion.action,
  };
}
