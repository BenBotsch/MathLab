import { useEffect } from "react";
import { getRun, watchRun } from "../api";
import { useClientStore } from "../state";
import { errorText } from "../errorText";
import { STATUS_LABELS, formatDuration } from "./RunHeader";

/**
 * Status cards, runtime and budget of a run (UI §3.3, §12.1; F-15.05). The cards show the F-09.05
 * run metrics from `GET /runs/{run_id}`; runtime and budget come from the same metrics view as
 * the remaining budget of the header. Every stream event triggers a reload; events arriving
 * during a reload are folded into one more reload, so a busy run costs at most two requests at
 * a time. There is deliberately no percentage for proof progress (UI §12.2): open and verified
 * goals are shown as counts, and budget use as "used of limit". The run detail lives in the
 * server state of the client store (F-15.15), shared with the run header.
 */
export function StatusCards({
  runId,
  fetchFn = fetch,
  retryMs,
}: {
  runId: string;
  fetchFn?: typeof fetch;
  retryMs?: number;
}) {
  const { state, dispatch } = useClientStore();

  useEffect(() => {
    const controller = new AbortController();
    let running = false;
    let again = false;
    const reload = async () => {
      if (running) {
        again = true;
        return;
      }
      running = true;
      do {
        again = false;
        try {
          const run = await getRun(runId, fetchFn);
          if (!controller.signal.aborted)
            dispatch({ kind: "server/run-loaded", detail: run });
        } catch (err) {
          if (!controller.signal.aborted)
            dispatch({
              kind: "server/run-failed",
              runId,
              message: errorText(err),
            });
        }
      } while (again && !controller.signal.aborted);
      running = false;
    };
    void reload();
    void watchRun(
      runId,
      () => void reload(),
      controller.signal,
      fetchFn,
      retryMs,
    );
    return () => controller.abort();
  }, [runId, fetchFn, retryMs, dispatch]);

  const error = state.server.runErrors[runId];
  const run = state.server.runs[runId];
  if (error !== undefined) return <p role="alert">{error}</p>;
  if (run === undefined) return <p>Lade Kennzahlen …</p>;
  const m = run.run_metrics;
  const created = run.created ?? null;
  const cards: [string, string | number][] = [
    ["Aktive Agenten", m.agents_active],
    ["Suchversuche", m.proof_attempts],
    ["Formal verifizierte Lemmata", m.verified_lemmas],
    ["Offene Teilziele", m.open_obligations],
    ["Run-Zustand", STATUS_LABELS[run.status]],
  ];
  const limit = (used: string, max: string | null) =>
    max === null ? used : `${used} von ${max}`;
  return (
    <section className="status-cards" aria-label="Statuskarten">
      <ul className="cards">
        {cards.map(([label, value]) => (
          <li key={label} className="card">
            <span className="card-label">{label}</span>
            <span className="card-value">{value}</span>
          </li>
        ))}
      </ul>
      <dl className="run-facts">
        <div>
          <dt>Laufzeit</dt>
          <dd>
            {limit(
              formatDuration(run.metrics.runtime_seconds_used),
              created && formatDuration(created.max_runtime_seconds),
            )}
          </dd>
        </div>
        <div>
          <dt>Modellaufrufe</dt>
          <dd>
            {limit(
              String(run.metrics.model_calls_used),
              created && String(created.max_model_calls),
            )}
          </dd>
        </div>
        <div>
          <dt>Tokens</dt>
          <dd>
            {limit(
              String(m.tokens_used),
              created?.max_tokens == null ? null : String(created.max_tokens),
            )}
            {m.attempts_without_token_count > 0 &&
              ` (${m.attempts_without_token_count} Versuche ohne Tokenzählung)`}
          </dd>
        </div>
      </dl>
    </section>
  );
}
