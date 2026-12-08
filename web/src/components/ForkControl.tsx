import { useState } from "react";
import { ApiRequestError, forkRun } from "../api";

/**
 * "Fork from Here" of UI §9.3 (F-19.08). At a historical point `at` it starts a new run whose
 * provenance names this run and sequence; live it re-runs the run with the same configuration.
 * The source run is not changed, so the button stays usable in the read-only replay.
 */
export function ForkControl({
  runId,
  at,
  fetchFn = fetch,
  onForked,
}: {
  runId: string;
  at: number | null;
  fetchFn?: typeof fetch;
  onForked: (runId: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fork = async () => {
    setBusy(true);
    setError(null);
    try {
      const started = await forkRun(runId, at, fetchFn);
      onForked(started.run_id);
    } catch (e) {
      setError(
        e instanceof ApiRequestError ? e.message : "Fork fehlgeschlagen",
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="fork-control">
      <button type="button" disabled={busy} onClick={() => void fork()}>
        {at === null ? "Re-Run" : `Fork ab Sequenz ${at}`}
      </button>
      {error !== null && <p role="alert">{error}</p>}
    </div>
  );
}
