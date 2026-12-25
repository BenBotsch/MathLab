import type { EventEnvelope } from "../api";
import {
  hypothesesOf,
  LEVEL_LABEL,
  RELATION_LABEL,
  type HypothesisInfo,
} from "../hypothesis";
import { eventsUntil } from "../replay";
import { useRunEvents } from "../useRunEvents";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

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
          <dd>{h.formal ? <code>{h.formal.leanCode}</code> : NOT_RECORDED}</dd>
        </div>
        <div>
          <dt>Definitionsbereiche und Voraussetzungen</dt>
          <dd>
            {h.formal
              ? [...h.formal.domains, ...h.formal.preconditions].join("; ") ||
                "keine"
              : NOT_RECORDED}
          </dd>
        </div>
      </dl>
      <Panel
        className="hypothesis-evidence"
        label="Empirische Evidenz"
        level={5}
      >
        <p className="hypothesis-note" role="note">
          Evidenz ist kein Beweis. Erkenntnisstufe: {LEVEL_LABEL[h.level]}.
        </p>
        {h.simulations.length === 0 ? (
          <EmptyState>Keine Simulationsläufe verknüpft.</EmptyState>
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
        {h.formal === null ? (
          <p>Gefundene Gegenbeispiele: {NOT_RECORDED}</p>
        ) : h.counterexamples.length === 0 ? (
          <p>Gefundene Gegenbeispiele: keine</p>
        ) : (
          <ul aria-label="Gegenbeispiele">
            {h.counterexamples.map((c) => (
              <li key={c.id}>
                {c.description || c.id}:{" "}
                {c.check === "VERIFIED"
                  ? "exakt geprüft"
                  : c.check === "REJECTED"
                    ? "Prüfung abgelehnt"
                    : "ungeprüft"}
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Panel
        className="hypothesis-obligations"
        label="Formale Beweispflichten"
        level={5}
      >
        <ul>
          {h.obligations.map((o) => (
            <li key={o}>{o}: offen</li>
          ))}
        </ul>
        {h.formal === null ? (
          <p>Verwandte bekannte Theoreme: {NOT_RECORDED}</p>
        ) : h.theorems.length === 0 ? (
          <p>Verwandte bekannte Theoreme: keine</p>
        ) : (
          <ul aria-label="Verwandte Theoreme">
            {h.theorems.map((t) => (
              <li key={`${t.relation}:${t.name}`}>
                {t.name} ({RELATION_LABEL[t.relation] ?? t.relation}
                {t.library ? `, ${t.library}` : ""})
              </li>
            ))}
          </ul>
        )}
      </Panel>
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
    <Panel
      className="hypothesis-inspector"
      label="Hypothesen-Inspector"
      title="Hypothesen"
      level={4}
    >
      {hypotheses.length === 0 ? (
        <EmptyState>Keine Hypothesen in diesem Run.</EmptyState>
      ) : (
        hypotheses.map((h) => <HypothesisCard key={h.id} hypothesis={h} />)
      )}
    </Panel>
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
    return <ErrorState>Hypothesen nicht ladbar</ErrorState>;
  return <HypothesisInspectorView events={eventsUntil(state.events, at)} />;
}
