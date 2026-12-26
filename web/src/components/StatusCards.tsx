import { useEffect } from "react";
import { getRun } from "../api";
import { useClientStore } from "../state";
import { errorText } from "../errorText";
import { subscribeRun } from "../runStream";
import { formatDuration } from "./RunHeader";
import { ErrorState } from "./ui/ErrorState";

/**
 * Runtime and budget use of a run as status cards (UI §3.3, §12.1; F-15.05). Status and counters
 * of UI §3.2 are in the run header and are not repeated here (F-15.30). Runtime and model calls
 * come from the same metrics view as the remaining budget of the header, tokens from the F-09.05
 * run metrics. Stream events trigger a reload through `createBatcher`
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
  if (error !== undefined) return <ErrorState>{error}</ErrorState>;
  if (run === undefined) return <p>Lade Kennzahlen …</p>;
  const m = run.run_metrics;
  const created = run.created ?? run.intake ?? null;
  const limit = (used: string, max: string | null) =>
    max === null ? used : `${used} von ${max}`;
  const cards: [string, string][] = [
    [
      "Laufzeit",
      limit(
        formatDuration(run.metrics.runtime_seconds_used),
        created && formatDuration(created.max_runtime_seconds),
      ),
    ],
    [
      "Modellaufrufe",
      limit(
        String(run.metrics.model_calls_used),
        created && String(created.max_model_calls),
      ),
    ],
    [
      "Tokens",
      limit(
        String(m.tokens_used),
        created?.max_tokens == null ? null : String(created.max_tokens),
      ) +
        (m.attempts_without_token_count > 0
          ? ` (${m.attempts_without_token_count} Versuche ohne Tokenzählung)`
          : ""),
    ],
  ];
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
    </section>
  );
}
