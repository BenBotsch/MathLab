import type { EventEnvelope, RunDetail } from "../api";
import {
  costPerProof,
  estimateSeries,
  formalSuccess,
  solverErrorRate,
  verifiedSteps,
  type EstimatePoint,
} from "../metrics";
import { useClientStore } from "../state";
import { useRunEvents } from "../useRunEvents";
import { formatDuration } from "./RunHeader";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

const NOT_RECORDED = "nicht erfasst";

function num(
  v: number | null | undefined,
  format: (v: number) => string = String,
): string {
  return v == null ? NOT_RECORDED : format(v);
}

export const percent = (v: number) => `${(v * 100).toFixed(1)} %`;
/** Rounded down, so that only a proof shows 1.00; no percentage, it is not a probability. */
const progress = (v: number) =>
  `${(Math.floor(v * 100) / 100).toFixed(2)} von 1`;
const seconds = (v: number) => formatDuration(v);

const BASIS: Record<EstimatePoint["basis"], string> = {
  MODEL_ESTIMATE: "Modellschätzung",
  HEURISTIC: "Heuristik",
  ATTEMPT: "Versuchsschätzung",
};

/** Value estimates as a line over the event sequence; the label says it is an estimate. */
function EstimateChart({ points }: { points: readonly EstimatePoint[] }) {
  const w = 240;
  const h = 60;
  const first = points[0]!.sequence;
  const span = Math.max(1, points[points.length - 1]!.sequence - first);
  const xy = points.map(
    (p) => [((p.sequence - first) / span) * w, h - p.value * h] as const,
  );
  return (
    <svg
      className="estimate-chart"
      viewBox={`-4 -4 ${w + 8} ${h + 8}`}
      role="img"
      aria-label={`Schätzverlauf mit ${points.length} Werten zwischen 0 und 1`}
    >
      <line className="estimate-axis" x1={0} y1={h} x2={w} y2={h} />
      <polyline
        className="estimate-line"
        fill="none"
        points={xy.map(([x, y]) => `${x},${y}`).join(" ")}
      />
      {xy.map(([x, y], i) => (
        <circle key={i} className="estimate-point" cx={x} cy={y} r={2.5} />
      ))}
    </svg>
  );
}

/**
 * Run figures of UI §12.1 and quality metrics of UI §12.2 (F-21.07). Formal Success is a status
 * without a percentage. Solvability and value estimates are marked "Schätzung"; their uncertainty
 * is not recorded by any event and is said to be missing rather than drawn.
 */
export function MetricsDashboardView({
  run,
  events,
}: {
  run: RunDetail;
  events: readonly EventEnvelope[];
}) {
  const m = run.run_metrics;
  const success = formalSuccess(m);
  const series = estimateSeries(events);
  const failures = Object.entries(m.failures_by_class ?? {}).sort(([a], [b]) =>
    a.localeCompare(b),
  );
  const rows: [string, string][] = [
    ["Abgeschlossene Agenten", String(m.agents_completed)],
    ["Suchzweige", String(m.search_branches)],
    ["Formal verifizierte Beweise", String(m.verified_proofs)],
    ["Geprüfter Fortschritt", num(m.verified_progress, progress)],
    ["CPU-Zeit", num(m.cpu_seconds, seconds)],
    ["GPU-Zeit", num(m.gpu_seconds, seconds)],
    ["Speicherhöchststand", num(m.peak_memory_bytes, (v) => `${v} Byte`)],
    [
      "Time to First Valid Lemma",
      num(m.time_to_first_valid_lemma_seconds, seconds),
    ],
    ["Time to Proof", num(m.time_to_proof_seconds, seconds)],
    ["Solver-Fehlerrate", num(solverErrorRate(m), percent)],
    ["Retries", String(m.retries ?? 0)],
  ];
  const solvability = m.estimated_solvability ?? null;
  return (
    <Panel className="metrics-dashboard" label="Metriken" level={3}>
      <Panel label="Run-Kennzahlen" level={4}>
        <p className="placeholder">
          Aktive Agenten, Suchversuche, verifizierte Lemmata und offene Ziele
          stehen in der Kopfzeile, Tokens im Überblick.
        </p>
        <dl className="run-facts">
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
          <div>
            <dt>Geschätzte Lösbarkeit</dt>
            <dd data-estimate>
              {solvability === null ? (
                NOT_RECORDED
              ) : (
                <>
                  <strong>Schätzung:</strong> {solvability.value.toFixed(2)}{" "}
                  (Versuch <code>{solvability.source_attempt_id}</code>, keine
                  Gewissheit)
                </>
              )}
            </dd>
          </div>
        </dl>
        {failures.length > 0 && (
          <ul aria-label="Fehler pro Klasse">
            {failures.map(([cls, n]) => (
              <li key={cls}>
                <code>{cls}</code>: {n}
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Panel label="Qualitätsmetriken" level={4}>
        <dl className="run-facts">
          <div>
            <dt>Formal Success</dt>
            <dd data-status={success}>
              {success === "PROVEN"
                ? "✓ formal bewiesen (Prüfnachweis liegt vor)"
                : "kein formal geprüfter Beweis"}
            </dd>
          </div>
          <div>
            <dt>Cost per Proof</dt>
            <dd>{num(costPerProof(m), (v) => v.toFixed(4))}</dd>
          </div>
          <div>
            <dt>Proof Length</dt>
            <dd>
              {verifiedSteps(events)} verifizierte Schritte; die Länge ist kein
              Wahrheitskriterium.
            </dd>
          </div>
          <div>
            <dt>Pass@k</dt>
            <dd>
              Benchmarkmetrik über mehrere Stichproben; verglichen wird nur bei
              gleichem Budget, nicht für einen einzelnen Run.
            </dd>
          </div>
        </dl>
        <Panel
          label="Value Estimate"
          title="Value Estimate (Schätzung)"
          level={5}
        >
          {series.length === 0 ? (
            <EmptyState>Keine Schätzungen erfasst.</EmptyState>
          ) : (
            <>
              <EstimateChart points={series} />
              <p>
                Modellschätzung, keine Gewissheit. Unsicherheit: nicht erfasst.
                Letzter Wert {series[series.length - 1]!.value.toFixed(2)} (
                {BASIS[series[series.length - 1]!.basis]}).
              </p>
            </>
          )}
        </Panel>
      </Panel>
    </Panel>
  );
}

/**
 * The dashboard of a run, a tab of the run view (F-15.32): it is mounted and opens the event
 * stream only once someone looks at it. Metrics come from the client store (kept current by the
 * status cards), events from the run stream.
 */
export function MetricsDashboard({
  runId,
  fetchFn = fetch,
}: {
  runId: string;
  fetchFn?: typeof fetch;
}) {
  const { state } = useClientStore();
  const events = useRunEvents(runId, fetchFn);
  const run = state.server.runs[runId];
  if (run === undefined) return null;
  if (events.kind === "failed")
    return <ErrorState>Metriken nicht ladbar</ErrorState>;
  if (events.kind === "loading") return <p>Lade Metriken …</p>;
  return <MetricsDashboardView run={run} events={events.events} />;
}
