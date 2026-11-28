import { useEffect, useState } from "react";
import { getRun, watchRun, type RunDetail } from "../api";
import { STATUS_LABELS, errorText, formatDuration } from "./RunHeader";

type Load =
  | { kind: "loading" }
  | { kind: "loaded"; run: RunDetail }
  | { kind: "failed"; message: string };

/**
 * Status cards, runtime and budget of a run (UI §3.3, §12.1; F-15.05). The cards show the F-09.05
 * run metrics from `GET /runs/{run_id}`; runtime and budget come from the same metrics view as
 * the remaining budget of the header. Every stream event triggers a reload; events arriving
 * during a reload are folded into one more reload, so a busy run costs at most two requests at
 * a time. There is deliberately no percentage for proof progress (UI §12.2): open and verified
 * goals are shown as counts, and budget use as "used of limit".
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
  const [load, setLoad] = useState<Load>({ kind: "loading" });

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
          if (!controller.signal.aborted) setLoad({ kind: "loaded", run });
        } catch (err) {
          if (!controller.signal.aborted)
            setLoad({ kind: "failed", message: errorText(err) });
        }
      } while (again && !controller.signal.aborted);
      running = false;
    };
    setLoad({ kind: "loading" });
    void reload();
    void watchRun(
      runId,
      () => void reload(),
      controller.signal,
      fetchFn,
      retryMs,
    );
    return () => controller.abort();
  }, [runId, fetchFn, retryMs]);

  if (load.kind === "loading") return <p>Lade Kennzahlen …</p>;
  if (load.kind === "failed") return <p role="alert">{load.message}</p>;
  const { run } = load;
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
