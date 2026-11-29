import katex from "katex";
import "katex/dist/katex.min.css";
import { useMemo } from "react";
import type { EventEnvelope } from "../api";
import {
  nodeDetails,
  stateDiff,
  type DiffGoal,
  type StateDiff,
  type StepCheck,
} from "../inspector";
import { eventsUntil } from "../replay";
import { useRunEvents } from "../useRunEvents";

/**
 * LaTeX through KaTeX. Invalid LaTeX is shown as an error inside the formula instead of breaking
 * the inspector; KaTeX escapes the input, so no markup of the event reaches the page.
 */
function Latex({ source }: { source: string }) {
  const html = useMemo(
    () =>
      katex.renderToString(source, {
        displayMode: true,
        throwOnError: false,
        trust: false,
      }),
    [source],
  );
  return (
    <div
      className="inspector-latex"
      data-testid="inspector-latex"
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

const GOAL_CHANGE: Record<DiffGoal["change"], { sign: string; label: string }> =
  {
    CLOSED: { sign: "−", label: "geschlossen" },
    ADDED: { sign: "+", label: "hinzugefügt" },
  };

const STEP_CHECK: Record<StepCheck, string> = {
  VERIFIED: "vom Prüfer bestätigt",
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
    <section aria-label="Proof State Diff">
      <h4>Proof State Diff</h4>
      <p>
        Schritt <code>{diff.tactic}</code>: {STEP_CHECK[diff.check]}
      </p>
      <ul className="diff-goals">
        <DiffGoalView goal={diff.closed} />
        {diff.added.map((goal) => (
          <DiffGoalView key={goal.nodeId} goal={goal} />
        ))}
      </ul>
      {diff.added.length === 0 && (
        <p className="placeholder">Der Schritt öffnet keine neuen Ziele.</p>
      )}
      <p className="inspector-source">
        Zustand vorher <code>{diff.fingerprintBefore ?? "nicht erfasst"}</code>,
        nachher <code>{diff.fingerprintAfter ?? "nicht erfasst"}</code>
      </p>
    </section>
  );
}

/** Statement, Lean goal and method of one node (UI §7.1 points 1 to 3; F-17.01). */
export function NodeInspectorView({
  events,
  nodeId,
}: {
  events: readonly EventEnvelope[];
  nodeId: string;
}) {
  const details = nodeDetails(events, nodeId);
  const diff = stateDiff(events, nodeId);
  if (details === null)
    return (
      <p className="placeholder">
        Zu diesem Knoten gibt es in diesem Stand kein Ereignis.
      </p>
    );
  return (
    <div className="node-inspector" data-version={details.sequence}>
      <section aria-label="Zielaussage">
        <h4>Zielaussage</h4>
        {details.latex === null ? (
          <p className="placeholder">
            Keine LaTeX-Fassung für diesen Knoten, siehe Lean-Aussage.
          </p>
        ) : (
          <Latex source={details.latex} />
        )}
      </section>
      <section aria-label="Lean-Aussage">
        <h4>Lean-Aussage</h4>
        {details.hypotheses.length > 0 && (
          <ul className="inspector-hypotheses" aria-label="Hypothesen">
            {details.hypotheses.map((h, i) => (
              <li key={i}>
                <code>{h}</code>
              </li>
            ))}
          </ul>
        )}
        <pre className="inspector-lean">
          <code>⊢ {details.target}</code>
        </pre>
        <p className="inspector-source">
          Knoten <code>{details.nodeId}</code>, Ereignis #{details.sequence}
        </p>
      </section>
      <section aria-label="Methode">
        <h4>Methode</h4>
        <dl>
          <dt>Methode</dt>
          <dd>{details.method ?? "keine (Wurzelziel)"}</dd>
          <dt>Taktik</dt>
          <dd>
            {details.tactic === null ? "keine" : <code>{details.tactic}</code>}
          </dd>
          <dt>Parameter</dt>
          <dd>nicht erfasst</dd>
        </dl>
      </section>
      {diff === null ? (
        <p className="placeholder">
          Wurzelziel: kein Schritt, kein Proof State Diff.
        </p>
      ) : (
        <StateDiffView diff={diff} />
      )}
    </div>
  );
}

/** The inspector of a run's node, following the live events and the replay position. */
export function NodeInspector({
  runId,
  nodeId,
  at,
  fetchFn = fetch,
}: {
  runId: string;
  nodeId: string;
  at: number | null;
  fetchFn?: typeof fetch;
}) {
  const state = useRunEvents(runId, fetchFn);
  if (state.kind === "loading") return <p>Lade Knoten …</p>;
  if (state.kind === "failed") return <p role="alert">Knoten nicht ladbar</p>;
  return (
    <NodeInspectorView events={eventsUntil(state.events, at)} nodeId={nodeId} />
  );
}
