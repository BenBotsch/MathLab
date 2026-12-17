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

/**
 * `CLOSED` and `ADDED` are changes of the proof state; `UNCHANGED` marks an open goal the step
 * leaves as it is (F-17.12).
 */
export type GoalChange = "CLOSED" | "ADDED" | "UNCHANGED";

export interface DiffLine {
  readonly text: string;
  /** `ADDED` for a hypothesis or target the goal before the step did not have. */
  readonly change: "ADDED" | "UNCHANGED";
}

export interface DiffGoal {
  readonly nodeId: string;
  readonly change: GoalChange;
  readonly hypotheses: readonly DiffLine[];
  readonly target: DiffLine;
}

export type StepCheck = "VERIFIED" | "REJECTED" | "UNCHECKED";

export interface StateDiff {
  readonly expansionId: string;
  readonly tactic: string;
  /**
   * The expanded goal. The step closes it in the proof state, unless the recorded state after the
   * step still holds it (a rejected step): then it is `UNCHANGED`.
   */
  readonly expanded: DiffGoal;
  /** The subgoals the step opens, in event order; empty when the step closes the goal outright. */
  readonly added: readonly DiffGoal[];
  /**
   * The other open goals of the state, which the step does not touch (F-17.12). Empty when the
   * step events carry no recorded state, so "empty" does not mean "no other open goals" then;
   * `recorded` tells the two apart.
   */
  readonly unchanged: readonly DiffGoal[];
  /** Whether the open goals before and after the step come from the events of the step. */
  readonly recorded: boolean;
  readonly check: StepCheck;
  readonly fingerprintBefore: string | null;
  readonly fingerprintAfter: string | null;
}

/** The open goals of a state as the step events record them. */
type Snapshot = ReadonlyMap<string, string>;

/**
 * Open goals of the recorded state `key` of a step event, by proof node id. `null` when the event
 * has none or it is malformed: events from before F-17.12 and manual proposals carry no state.
 */
function snapshot(
  payload: Record<string, unknown>,
  key: string,
): Snapshot | null {
  const value = payload[key];
  if (typeof value !== "object" || value === null) return null;
  const goals = (value as { goals?: unknown }).goals;
  if (!Array.isArray(goals)) return null;
  const state = new Map<string, string>();
  for (const entry of goals as unknown[]) {
    if (typeof entry !== "object" || entry === null) return null;
    const record = entry as Record<string, unknown>;
    const id = text(record, "proof_node_id");
    const goal = text(record, "goal");
    if (id === null || goal === null || state.has(id)) return null;
    state.set(id, goal);
  }
  return state;
}

function whole(goal: string, change: GoalChange, nodeId: string): DiffGoal {
  const { hypotheses, target } = splitGoal(goal);
  return {
    nodeId,
    change,
    hypotheses: hypotheses.map((text) => ({ text, change: "UNCHANGED" })),
    target: { text: target, change: "UNCHANGED" },
  };
}

/** A subgoal compared with the goal before the step, line by line (UI §7.1 point 4). */
function against(before: string, goal: string, nodeId: string): DiffGoal {
  const old = splitGoal(before);
  const known = new Set(old.hypotheses);
  const { hypotheses, target } = splitGoal(goal);
  return {
    nodeId,
    change: "ADDED",
    hypotheses: hypotheses.map((text) => ({
      text,
      change: known.has(text) ? "UNCHANGED" : "ADDED",
    })),
    target: {
      text: target,
      change: target === old.target ? "UNCHANGED" : "ADDED",
    },
  };
}

/**
 * Proof state before and after the step of `nodeId` (UI §7.1 point 4; F-17.02).
 *
 * The subgoals are read from the proof graph: before the step is the expanded goal, after it are the
 * subgoals of the expansion. For a goal the step is the expansion that created it; for an expansion
 * it is the expansion itself. The root goal has no step and gets `null`. Whether the step was
 * checked comes only from `proof.step.verified` and `proof.step.rejected` of the expansion's
 * `step_id`; "closed" here is the change of the proof state, never a verification claim.
 *
 * The state before the step comes from `proof.step.proposed`, the state after it from the checker
 * event of the same `step_id`, each next to the fingerprint of that very text (F-17.12). Both are
 * needed for the open goals the step leaves untouched; they are `unchanged`. A state that does not
 * hold the expanded goal, or events without a state, give no such goals (`recorded` is false).
 */
export function stateDiff(
  events: readonly EventEnvelope[],
  nodeId: string,
): StateDiff | null {
  const goals = new Map<string, { goal: string; parent: string | null }>();
  const children = new Map<string, string[]>();
  const expansions = new Map<
    string,
    { goal: string; action: string; step: string | null }
  >();
  const proposed = new Map<
    string,
    { fingerprint: string; state: Snapshot | null }
  >();
  const checked = new Map<
    string,
    { check: StepCheck; fingerprint: string | null; state: Snapshot | null }
  >();
  for (const { type, payload } of events) {
    if (type === "proof.goal.created") {
      const id = text(payload, "proof_node_id");
      const goal = text(payload, "goal");
      const parent = text(payload, "parent_node_id");
      if (id === null || goal === null || goals.has(id)) continue;
      if (parent !== null && !expansions.has(parent)) continue;
      goals.set(id, { goal, parent });
      if (parent !== null)
        children.set(parent, [...(children.get(parent) ?? []), id]);
    } else if (type === "proof.expansion.created") {
      const id = text(payload, "expansion_id");
      const goal = text(payload, "goal_node_id");
      const action = text(payload, "action");
      if (id === null || goal === null || action === null) continue;
      if (expansions.has(id) || !goals.has(goal)) continue;
      expansions.set(id, { goal, action, step: text(payload, "step_id") });
    } else if (type === "proof.step.proposed") {
      const step = text(payload, "step_id");
      const fingerprint = text(payload, "state_before_fingerprint");
      if (step !== null && fingerprint !== null && !proposed.has(step))
        proposed.set(step, {
          fingerprint,
          state: snapshot(payload, "state_before"),
        });
    } else if (
      type === "proof.step.verified" ||
      type === "proof.step.rejected"
    ) {
      const step = text(payload, "step_id");
      if (step === null || checked.has(step)) continue;
      if (
        type === "proof.step.verified" &&
        text(payload, "verification_result_id") === null
      )
        continue;
      checked.set(step, {
        check: type === "proof.step.verified" ? "VERIFIED" : "REJECTED",
        fingerprint: text(payload, "state_after_fingerprint"),
        state: snapshot(payload, "state_after"),
      });
    }
  }
  const expansionId = expansions.has(nodeId)
    ? nodeId
    : (goals.get(nodeId)?.parent ?? null);
  if (expansionId === null) return null;
  const expansion = expansions.get(expansionId)!;
  const before = goals.get(expansion.goal)!.goal;
  const result =
    expansion.step === null ? undefined : checked.get(expansion.step);
  const start =
    expansion.step === null ? undefined : proposed.get(expansion.step);
  const stateBefore = start?.state ?? null;
  const stateAfter = result?.state ?? null;
  const recorded =
    stateBefore !== null &&
    stateAfter !== null &&
    stateBefore.has(expansion.goal);
  const stillOpen = recorded && stateAfter.has(expansion.goal);
  return {
    expansionId,
    tactic: expansion.action,
    expanded: whole(before, stillOpen ? "UNCHANGED" : "CLOSED", expansion.goal),
    added: (children.get(expansionId) ?? []).map((id) =>
      against(before, goals.get(id)!.goal, id),
    ),
    unchanged: recorded
      ? [...stateBefore].flatMap(([id, goal]) =>
          id !== expansion.goal && stateAfter.get(id) === goal
            ? [whole(goal, "UNCHANGED", id)]
            : [],
        )
      : [],
    recorded,
    check: result?.check ?? "UNCHECKED",
    fingerprintBefore: start?.fingerprint ?? null,
    fingerprintAfter: result?.fingerprint ?? null,
  };
}

/** One known alternative: another expansion of the same goal (UI §7.1 point 9; F-17.07). */
export interface Alternative {
  readonly expansionId: string;
  readonly method: string | null;
  readonly tactic: string;
  readonly sequence: number;
  readonly check: StepCheck;
}

/**
 * Alternatives of a node, grouped by verification status. For a goal these are all expansions of
 * that goal; for an expansion the other expansions of the same goal.
 * The status comes only from `proof.step.verified` with a `verification_result_id` or from
 * `proof.step.rejected` of the expansion's `step_id`; everything else stays `UNCHECKED`.
 */
export function alternatives(
  events: readonly EventEnvelope[],
  nodeId: string,
): Record<StepCheck, Alternative[]> {
  const goals = new Set<string>();
  const expansions: {
    id: string;
    goal: string;
    kind: string | null;
    action: string;
    step: string | null;
    sequence: number;
  }[] = [];
  const checked = new Map<string, StepCheck>();
  for (const { type, payload, sequence } of events) {
    if (type === "proof.goal.created") {
      const id = text(payload, "proof_node_id");
      if (id !== null) goals.add(id);
    } else if (type === "proof.expansion.created") {
      const id = text(payload, "expansion_id");
      const goal = text(payload, "goal_node_id");
      const action = text(payload, "action");
      if (id === null || goal === null || action === null) continue;
      if (expansions.some((x) => x.id === id)) continue;
      expansions.push({
        id,
        goal,
        kind: text(payload, "action_kind"),
        action,
        step: text(payload, "step_id"),
        sequence,
      });
    } else if (
      type === "proof.step.verified" ||
      type === "proof.step.rejected"
    ) {
      const step = text(payload, "step_id");
      if (step === null || checked.has(step)) continue;
      if (
        type === "proof.step.verified" &&
        text(payload, "verification_result_id") === null
      )
        continue;
      checked.set(
        step,
        type === "proof.step.verified" ? "VERIFIED" : "REJECTED",
      );
    }
  }
  const groups: Record<StepCheck, Alternative[]> = {
    VERIFIED: [],
    REJECTED: [],
    UNCHECKED: [],
  };
  // A goal: all of its expansions. An expansion: the other expansions of its goal.
  const own = expansions.find((x) => x.id === nodeId);
  const target = own?.goal ?? (goals.has(nodeId) ? nodeId : null);
  if (target === null) return groups;
  for (const x of expansions) {
    if (x.goal !== target || x.id === nodeId) continue;
    const check =
      (x.step === null ? undefined : checked.get(x.step)) ?? "UNCHECKED";
    groups[check].push({
      expansionId: x.id,
      method: x.kind,
      tactic: x.action,
      sequence: x.sequence,
      check,
    });
  }
  return groups;
}
