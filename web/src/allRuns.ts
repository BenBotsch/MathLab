import { useEffect, useState } from "react";
import { listRuns, type EventEnvelope } from "./api";
import { loadProjection } from "./state";

/** Stored events of every run; a run whose events fail to load is listed in `failedRuns`. */
export type AllRuns =
  | { kind: "loading" }
  | { kind: "failed" }
  | {
      kind: "loaded";
      runs: readonly { runId: string; events: readonly EventEnvelope[] }[];
      failedRuns: readonly string[];
    };

/**
 * Loads the run list and the stored events of each run once, for pages across runs
 * (F-18.07, F-19.10). One failing run does not hide the others.
 */
export function useAllRuns(fetchFn: typeof fetch = fetch): AllRuns {
  const [state, setState] = useState<AllRuns>({ kind: "loading" });
  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const { runs } = await listRuns(fetchFn);
        const results = await Promise.all(
          runs.map(async ({ run_id }) => {
            try {
              const { events } = await loadProjection(run_id, fetchFn);
              return { runId: run_id, events };
            } catch {
              return { runId: run_id, events: null };
            }
          }),
        );
        if (!active) return;
        setState({
          kind: "loaded",
          runs: results.flatMap(({ runId, events }) =>
            events === null ? [] : [{ runId, events }],
          ),
          failedRuns: results
            .filter(({ events }) => events === null)
            .map(({ runId }) => runId),
        });
      } catch {
        if (active) setState({ kind: "failed" });
      }
    })();
    return () => {
      active = false;
    };
  }, [fetchFn]);
  return state;
}
