import { useState } from "react";
import { forkRun } from "../api";
import { errorText } from "../errorText";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";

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
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="fork-control">
      <Button disabled={busy} onClick={() => void fork()}>
        {at === null ? "Re-Run" : `Fork ab Sequenz ${at}`}
      </Button>
      {error !== null && <ErrorState>{error}</ErrorState>}
    </div>
  );
}
