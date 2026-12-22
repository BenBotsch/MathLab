import { useEffect } from "react";
import { getRun } from "../api";
import { useClientStore } from "../state";
import { errorText } from "../errorText";
import { subscribeRun } from "../runStream";
import { STATUS_LABELS, formatDuration } from "./RunHeader";

/**
 * Status cards, runtime and budget of a run (UI §3.3, §12.1; F-15.05). The cards show the F-09.05
 * run metrics from `GET /runs/{run_id}`; runtime and budget come from the same metrics view as
 * the remaining budget of the header. Stream events trigger a reload through `createBatcher`
 * (F-15.23): the first event after a quiet period at once, further ones at most every 250 ms
 * together, so a busy run costs a few requests per second (UI §18.1). Events arriving during a
 * reload are folded into one more reload, so at most two requests are in flight. There is
 * deliberately no percentage for proof progress (UI §12.2): open and verified goals are shown
 * as counts, and budget use as "used of limit". The run detail lives in the server state of the
 * client store (F-15.15), shared with the run header.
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
    let active = true;
    let running = false;
    // Highest sequence the stream has announced, and the one the loaded run accounts for.
    let wanted = 0;
    let seen = 0;
    const reload = async () => {
      running = true;
      do {
        const requested = wanted;
        try {
          const run = await getRun(runId, fetchFn);
          seen = Math.max(run.last_sequence, requested);
          if (active) dispatch({ kind: "server/run-loaded", detail: run });
        } catch (err) {
          seen = requested;
          if (active)
            dispatch({
              kind: "server/run-failed",
              runId,
              message: errorText(err),
            });
        }
      } while (active && wanted > seen);
      running = false;
    };
    void reload();
    // The reload fetches the whole run, so a batch needs one reload however many events it holds.
    const changed = (latest: number) => {
      wanted = Math.max(wanted, latest);
      if (!running && wanted > seen) void reload();
    };
    const unsubscribe = subscribeRun(
      runId,
      {
        onLoad: (_, latest) => changed(latest),
        onEvents: (_, __, latest) => changed(latest),
        // Without the events the stream cannot say what changed: ask for the run at each retry.
        onFailed: () => {
          if (!running) void reload();
        },
      },
      fetchFn,
      retryMs,
    );
    return () => {
      active = false;
      unsubscribe();
    };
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
