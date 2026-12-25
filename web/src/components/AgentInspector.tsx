import {
  agentHistory,
  type HistoryKind,
  type ToolGrant,
} from "../agentInspector";
import type { EventEnvelope } from "../api";
import { resultStatusLabel } from "../statusLabels";
import { EmptyState } from "./ui/EmptyState";
import { Panel } from "./ui/Panel";

const KIND_LABEL: Record<HistoryKind, string> = {
  SUBTASK: "Subtask",
  TOOL: "Toolaufruf",
  TOOL_RESULT: "Toolergebnis",
  STATUS: "Status",
};

/**
 * Agent inspector (UI §7.3; F-17.09): the structured outputs of one execution. The heading and the
 * note say what this is, so it is never read as a record of the model's internal reasoning.
 * Tool rights come from `agent.started` of the same execution (F-17.13); without them the view
 * says they are not recorded.
 */
/** Tool rights of the execution; a restricted parameter lists its allowed values. */
export function ToolGrants({
  grants,
}: {
  grants: readonly ToolGrant[] | null;
}) {
  if (grants === null) return <>nicht erfasst</>;
  if (grants.length === 0) return <>keine</>;
  return (
    <ul aria-label="Toolrechte">
      {grants.map((g) => {
        const limits = Object.entries(g.parameters).map(
          ([name, values]) => `${name} ∈ {${values.join(", ")}}`,
        );
        return (
          <li key={g.tool}>
            <code>{g.tool}</code>
            {limits.length > 0 && ` (${limits.join("; ")})`}
          </li>
        );
      })}
    </ul>
  );
}

export function AgentInspector({
  events,
  executionId,
}: {
  events: readonly EventEnvelope[];
  executionId: string;
}) {
  const history = agentHistory(events, executionId);
  return (
    <Panel className="agent-inspector" label="Strukturierte Ausgaben" level={4}>
      <p className="inspector-source">
        Gezeigt werden nur aufgezeichnete Ereignisse, Toolein- und -ausgaben und
        gemeldete Ergebnisse, kein Mitschnitt interner Gedanken des Modells.
      </p>
      <dl>
        <dt>Toolrechte</dt>
        <dd>
          <ToolGrants grants={history.toolGrants} />
        </dd>
        <dt>Retries</dt>
        <dd>{history.retries}</dd>
      </dl>
      <h5>Verlauf</h5>
      {history.entries.length === 0 ? (
        <EmptyState>Keine Subtasks oder Toolaufrufe.</EmptyState>
      ) : (
        <ol className="agent-history" aria-label="Verlauf">
          {history.entries.map((e) => (
            <li key={e.sequence} data-error={e.error || undefined}>
              #{e.sequence} {KIND_LABEL[e.kind]}:{" "}
              {e.error && <strong>Fehler </strong>}
              <code>{e.text}</code>
            </li>
          ))}
        </ol>
      )}
      <h5>Kontext und abgerufene Lemmata</h5>
      {history.resources.length === 0 ? (
        <EmptyState>Keine Ressourcen erfasst.</EmptyState>
      ) : (
        <ul aria-label="Kontext">
          {history.resources.map((r, i) => (
            <li key={i}>
              {r.kind} <code>{r.reference}</code>
            </li>
          ))}
        </ul>
      )}
      <h5>Gemeldete Ergebnisse und Begründungen</h5>
      {history.results.length === 0 ? (
        <EmptyState>Kein Ergebnis gemeldet.</EmptyState>
      ) : (
        <ul aria-label="Ergebnisse">
          {history.results.map((r) => (
            <li key={r.sequence}>
              {r.status === null ? "?" : resultStatusLabel(r.status)} mit
              Methode <code>{r.method ?? "?"}</code>
              {r.remainingGoals !== null &&
                `, ${r.remainingGoals} offene Ziele`}
              {r.nextAction && `, nächster Schritt: ${r.nextAction}`}
              {r.downgraded.length > 0 &&
                `, herabgestuft: ${r.downgraded.join(", ")}`}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
