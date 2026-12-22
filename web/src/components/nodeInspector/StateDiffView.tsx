import type { DiffGoal, StateDiff, StepCheck } from "../../inspector";
import { EmptyState } from "../ui/EmptyState";
import { Panel } from "../ui/Panel";

const GOAL_CHANGE: Record<DiffGoal["change"], { sign: string; label: string }> =
  {
    CLOSED: { sign: "−", label: "geschlossen" },
    ADDED: { sign: "+", label: "hinzugefügt" },
    UNCHANGED: { sign: "=", label: "unverändert" },
  };

const STEP_CHECK: Record<StepCheck, string> = {
  VERIFIED: "verifiziert",
  REJECTED: "abgelehnt",
  UNCHECKED: "nicht geprüft",
};

/** One goal of the diff; sign and label mark the change, not colour alone (UI §14.2). */
function DiffGoalView({ goal }: { goal: DiffGoal }) {
  const { sign, label } = GOAL_CHANGE[goal.change];
  return (
    <li className="diff-goal" data-change={goal.change}>
      <span className="diff-mark">
        {sign} {label}
      </span>
      <pre className="inspector-lean">
        {goal.hypotheses.map((line, i) => (
          <span key={i} className="diff-line" data-change={line.change}>
            {line.change === "ADDED" ? "+ " : "  "}
            {line.text}
            {"\n"}
          </span>
        ))}
        <span className="diff-line" data-change={goal.target.change}>
          {goal.target.change === "ADDED" ? "+ " : "  "}⊢ {goal.target.text}
        </span>
      </pre>
    </li>
  );
}

/** Proof state before and after the step of a node as a diff (UI §7.1 point 4; F-17.02). */
export function StateDiffView({ diff }: { diff: StateDiff }) {
  return (
    <Panel label="Proof State Diff" level={4}>
      <p>
        Schritt <code>{diff.tactic}</code>: {STEP_CHECK[diff.check]}
      </p>
      <ul className="diff-goals">
        <DiffGoalView goal={diff.expanded} />
        {diff.added.map((goal) => (
          <DiffGoalView key={goal.nodeId} goal={goal} />
        ))}
        {diff.unchanged.map((goal) => (
          <DiffGoalView key={goal.nodeId} goal={goal} />
        ))}
      </ul>
      {diff.added.length === 0 && (
        <EmptyState>Der Schritt öffnet keine neuen Ziele.</EmptyState>
      )}
      {!diff.recorded && (
        <p className="placeholder">
          Die offenen Ziele vor und nach dem Schritt sind nicht erfasst; weitere
          offene Ziele fehlen daher in dieser Ansicht.
        </p>
      )}
      <p className="inspector-source">
        Zustand vorher <code>{diff.fingerprintBefore ?? "nicht erfasst"}</code>,
        nachher <code>{diff.fingerprintAfter ?? "nicht erfasst"}</code>
      </p>
    </Panel>
  );
}
