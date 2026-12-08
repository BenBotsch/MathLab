import type { EventEnvelope } from "../api";
import { hypothesesOf, LEVEL_LABEL, type HypothesisInfo } from "../hypothesis";
import { eventsUntil } from "../replay";
import { useRunEvents } from "../useRunEvents";

const NOT_RECORDED = "nicht erfasst";

/** One hypothesis: wording, evidence and obligations in separate, labelled sections. */
export function HypothesisCard({
  hypothesis: h,
}: {
  hypothesis: HypothesisInfo;
}) {
  return (
    <details className="hypothesis" aria-label={`Hypothese ${h.statement}`}>
      <summary>
        {h.statement}{" "}
        <span className="hypothesis-level" data-level={h.level}>
          {LEVEL_LABEL[h.level]}
        </span>
      </summary>
      <dl className="run-facts">
        <div>
          <dt>Ursprünglicher Wortlaut</dt>
          <dd>{h.statement}</dd>
        </div>
        <div>
          <dt>Formale Version</dt>
          <dd>{NOT_RECORDED}</dd>
        </div>
        <div>
          <dt>Definitionsbereiche und Voraussetzungen</dt>
          <dd>{NOT_RECORDED}</dd>
        </div>
      </dl>
      <section className="hypothesis-evidence" aria-label="Empirische Evidenz">
        <h5>Empirische Evidenz</h5>
        <p className="hypothesis-note" role="note">
          Evidenz ist kein Beweis. Erkenntnisstufe: {LEVEL_LABEL[h.level]}.
        </p>
        {h.simulations.length === 0 ? (
          <p>Keine Simulationsläufe verknüpft.</p>
        ) : (
          <ul aria-label="Simulationsläufe">
            {h.simulations.map((s) => (
              <li key={s.runId}>
                <code>{s.runId}</code>: {s.samples} Fälle
              </li>
            ))}
          </ul>
        )}
        {h.findings.length > 0 && (
          <dl aria-label="Befunde">
            {h.findings.map(([key, text]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{text}</dd>
              </div>
            ))}
          </dl>
        )}
        <p>Gefundene Gegenbeispiele: {NOT_RECORDED}</p>
      </section>
      <section
        className="hypothesis-obligations"
        aria-label="Formale Beweispflichten"
      >
        <h5>Formale Beweispflichten</h5>
        <ul>
          {h.obligations.map((o) => (
            <li key={o}>{o}: offen</li>
          ))}
        </ul>
        <p>Verwandte bekannte Theoreme: {NOT_RECORDED}</p>
      </section>
    </details>
  );
}

export function HypothesisInspectorView({
  events,
}: {
  events: readonly EventEnvelope[];
}) {
  const hypotheses = hypothesesOf(events);
  return (
    <section className="hypothesis-inspector" aria-label="Hypothesen-Inspector">
      <h4>Hypothesen</h4>
      {hypotheses.length === 0 ? (
        <p className="placeholder">Keine Hypothesen in diesem Run.</p>
      ) : (
        hypotheses.map((h) => <HypothesisCard key={h.id} hypothesis={h} />)
      )}
    </section>
  );
}

/** Hypotheses of a run at the replay position (UI §7.2; F-17.08). */
export function HypothesisInspector({
  runId,
  at,
  fetchFn = fetch,
}: {
  runId: string;
  at: number | null;
  fetchFn?: typeof fetch;
}) {
  const state = useRunEvents(runId, fetchFn);
  if (state.kind === "loading") return <p>Lade Hypothesen …</p>;
  if (state.kind === "failed")
    return <p role="alert">Hypothesen nicht ladbar</p>;
  return <HypothesisInspectorView events={eventsUntil(state.events, at)} />;
}
