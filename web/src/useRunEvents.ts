import { useEffect, useState } from "react";
import { watchRun, type EventEnvelope } from "./api";
import { loadProjection, project, type EventProjection } from "./state";

export type RunEvents =
  | { kind: "loading" }
  | { kind: "failed" }
  | { kind: "loaded"; events: readonly EventEnvelope[] };

/**
 * Stored events of a run, followed live through the event stream (F-19.01, F-18.01). A message
 * without envelope or a skipped sequence reloads the stored events, so no event is lost.
 */
export function useRunEvents(
  runId: string,
  fetchFn: typeof fetch = fetch,
  retryMs?: number,
): RunEvents {
  const [state, setState] = useState<RunEvents>({ kind: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let current: EventProjection | null = null;
    let reloading = false;
    const show = (next: EventProjection) => {
      current = next;
      if (!signal.aborted) setState({ kind: "loaded", events: next.events });
    };
    const reload = async (): Promise<EventProjection | null> => {
      if (reloading) return null;
      reloading = true;
      try {
        const loaded = await loadProjection(runId, fetchFn);
        show(loaded);
        return loaded;
      } catch {
        if (!signal.aborted) setState({ kind: "failed" });
        return null;
      } finally {
        reloading = false;
      }
    };
    const onEvent = (_: number, event?: EventEnvelope) => {
      if (current === null || reloading) return;
      if (event === undefined) {
        void reload();
        return;
      }
      const next = project(current, [event]);
      if (next.gapAfter !== null) void reload();
      else if (next !== current) show(next);
    };
    setState({ kind: "loading" });
    void reload().then((loaded) => {
      if (loaded === null || signal.aborted) return;
      void watchRun(
        runId,
        onEvent,
        signal,
        fetchFn,
        retryMs,
        loaded.lastSequence,
      );
    });
    return () => controller.abort();
  }, [runId, fetchFn, retryMs]);
  return state;
}
