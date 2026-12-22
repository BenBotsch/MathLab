import { useEffect, useState } from "react";
import type { EventEnvelope } from "./api";
import { subscribeRun } from "./runStream";
import type { EventProjection } from "./state";

export type RunEvents =
  | { kind: "loading" }
  | { kind: "failed" }
  | { kind: "loaded"; events: readonly EventEnvelope[] };

/**
 * Stored events of a run, followed live through the run's shared event stream (F-19.01, F-18.01,
 * F-19.14). Batching and reloading are the stream's job, see `runStream.ts`.
 */
export function useRunEvents(
  runId: string,
  fetchFn: typeof fetch = fetch,
  retryMs?: number,
): RunEvents {
  const [state, setState] = useState<RunEvents>({ kind: "loading" });
  useEffect(() => {
    const show = (projection: EventProjection) =>
      setState({ kind: "loaded", events: projection.events });
    setState({ kind: "loading" });
    return subscribeRun(
      runId,
      {
        onLoad: show,
        onEvents: show,
        onFailed: () => setState({ kind: "failed" }),
      },
      fetchFn,
      retryMs,
    );
  }, [runId, fetchFn, retryMs]);
  return state;
}
