import { useEffect, useState } from "react";
import { watchRun, type EventEnvelope } from "./api";
import { loadProjection, project, type EventProjection } from "./state";
import { createBatcher } from "./updateBatch";

export type RunEvents =
  | { kind: "loading" }
  | { kind: "failed" }
  | { kind: "loaded"; events: readonly EventEnvelope[] };

/**
 * Stored events of a run, followed live through the event stream (F-19.01, F-18.01). A message
 * without envelope or a skipped sequence reloads the stored events, so no event is lost.
 *
 * At a high event rate the views draw the events in batches, a few times per second (UI §18.1;
 * F-19.13): every event reaches the list, only the redraw is aggregated.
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
    const batch = createBatcher<EventEnvelope>((events) => {
      if (current === null || reloading || signal.aborted) return;
      const next = project(current, events);
      if (next.gapAfter !== null) void reload();
      else if (next !== current) show(next);
    });
    const onEvent = (_: number, event?: EventEnvelope) => {
      if (current === null || reloading) return;
      if (event === undefined) {
        // The stored events include everything the batch still holds.
        batch.cancel();
        void reload();
        return;
      }
      batch.push(event);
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
    return () => {
      batch.cancel();
      controller.abort();
    };
  }, [runId, fetchFn, retryMs]);
  return state;
}
