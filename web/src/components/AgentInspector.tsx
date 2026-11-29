import { agentHistory, type HistoryKind } from "../agentInspector";
import type { EventEnvelope } from "../api";

const KIND_LABEL: Record<HistoryKind, string> = {
  SUBTASK: "Subtask",
  TOOL: "Toolaufruf",
  TOOL_RESULT: "Toolergebnis",
  STATUS: "Status",
};

/**
 * Agent inspector (UI §7.3; F-17.09): the structured outputs of one execution. The heading and the
 * note say what this is, so it is never read as a record of the model's internal reasoning.
 * Tool rights are not part of the events yet and are shown as not recorded.
 */
export function AgentInspector({
  events,
  executionId,
}: {
  events: readonly EventEnvelope[];
  executionId: string;
}) {
  const history = agentHistory(events, executionId);
  return (
    <section className="agent-inspector" aria-label="Strukturierte Ausgaben">
      <h4>Strukturierte Ausgaben</h4>
      <p className="inspector-source">
        Gezeigt werden nur aufgezeichnete Ereignisse, Toolein- und -ausgaben und
        gemeldete Ergebnisse, kein Mitschnitt interner Gedanken des Modells.
      </p>
      <dl>
        <dt>Toolrechte</dt>
        <dd>nicht erfasst</dd>
        <dt>Retries</dt>
        <dd>{history.retries}</dd>
      </dl>
      <h5>Verlauf</h5>
      {history.entries.length === 0 ? (
        <p className="placeholder">Keine Subtasks oder Toolaufrufe.</p>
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
        <p className="placeholder">Keine Ressourcen erfasst.</p>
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
        <p className="placeholder">Kein Ergebnis gemeldet.</p>
      ) : (
        <ul aria-label="Ergebnisse">
          {history.results.map((r) => (
            <li key={r.sequence}>
              {r.status ?? "?"} mit Methode <code>{r.method ?? "?"}</code>
              {r.remainingGoals !== null &&
                `, ${r.remainingGoals} offene Ziele`}
              {r.nextAction && `, nächster Schritt: ${r.nextAction}`}
              {r.downgraded.length > 0 &&
                `, herabgestuft: ${r.downgraded.join(", ")}`}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
