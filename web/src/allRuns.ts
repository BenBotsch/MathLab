import { useMemo } from "react";
import { listRuns, type EventEnvelope } from "./api";
import { loadProjection } from "./state";
import { useLoad } from "./useLoad";

/** Stored events of every run; a run whose events fail to load is listed in `failedRuns`. */
export type AllRuns =
  | { kind: "loading" }
  | { kind: "failed"; retry: () => void }
  | {
      kind: "loaded";
      runs: readonly { runId: string; events: readonly EventEnvelope[] }[];
      failedRuns: readonly string[];
    };

async function loadRuns(fetchFn: typeof fetch) {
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
  return {
    runs: results.flatMap(({ runId, events }) =>
      events === null ? [] : [{ runId, events }],
    ),
    failedRuns: results
      .filter(({ events }) => events === null)
      .map(({ runId }) => runId),
  };
}

/**
 * Loads the run list and the stored events of each run once, for pages across runs
 * (F-18.07, F-19.10). One failing run does not hide the others.
 */
export function useAllRuns(fetchFn: typeof fetch = fetch): AllRuns {
  const { data, error, reload } = useLoad(loadRuns, fetchFn, "");
  // Kept stable per answer: pages derive their rows from it.
  const loaded = useMemo(
    () => (data === undefined ? null : { kind: "loaded" as const, ...data }),
    [data],
  );
  if (error !== undefined) return { kind: "failed", retry: reload };
  return loaded ?? { kind: "loading" };
}
