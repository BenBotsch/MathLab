// One event stream per run (F-19.14). All views of a run share the stored events and one SSE
// connection: a browser allows about six HTTP/1.1 connections per server, so a stream per view
// blocks every further request.

import { watchRun, type EventEnvelope } from "./api";
import { loadProjection, project, type EventProjection } from "./state";
import { createBatcher } from "./updateBatch";

/** Pause before a failed load or a lost stream is tried again. */
export const RETRY_MS = 1000;

/**
 * What a view learns about its run. `latest` is the highest sequence the server has announced,
 * which can be ahead of the projection for a message without envelope.
 */
export interface RunSubscriber {
  /** The stored events were loaded or reloaded. */
  onLoad(projection: EventProjection, latest: number): void;
  /** A batch of live events was added to the projection. */
  onEvents(
    projection: EventProjection,
    events: readonly EventEnvelope[],
    latest: number,
  ): void;
  onFailed?(): void;
}

interface Source {
  readonly subscribers: Set<RunSubscriber>;
  /** Hand the current state to a subscriber that joins late. */
  greet(subscriber: RunSubscriber): void;
  close(): void;
}

// Keyed by the fetch function too: another `fetchFn` talks to another backend.
const sources = new WeakMap<typeof fetch, Map<string, Source>>();

function openSource(
  runId: string,
  fetchFn: typeof fetch,
  retryMs: number,
): Source {
  const controller = new AbortController();
  const { signal } = controller;
  const subscribers = new Set<RunSubscriber>();
  let projection: EventProjection | null = null;
  let failed = false;
  let reloading = false;
  let watching = false;
  let latest = 0;
  // Highest sequence that arrived during a reload and may be missing from its result.
  let missed = 0;
  let retry: ReturnType<typeof setTimeout> | undefined;

  const reload = async (): Promise<void> => {
    if (reloading || signal.aborted) return;
    clearTimeout(retry);
    reloading = true;
    missed = 0;
    let loaded: EventProjection;
    try {
      loaded = await loadProjection(runId, fetchFn);
    } catch {
      reloading = false;
      if (signal.aborted) return;
      failed = true;
      for (const s of subscribers) s.onFailed?.();
      retry = setTimeout(() => void reload(), retryMs);
      return;
    }
    reloading = false;
    if (signal.aborted) return;
    projection = loaded;
    failed = false;
    latest = Math.max(latest, loaded.lastSequence);
    for (const s of subscribers) s.onLoad(loaded, latest);
    if (!watching) {
      watching = true;
      void watchRun(
        runId,
        onMessage,
        signal,
        fetchFn,
        retryMs,
        loaded.lastSequence,
      );
    } else if (missed > loaded.lastSequence) void reload();
  };

  // At a high event rate the views take the events in batches, a few times per second (UI §18.1;
  // F-16.12). Every event reaches the projection; only the redraw is aggregated.
  const batch = createBatcher<EventEnvelope>((events) => {
    if (signal.aborted || projection === null) return;
    if (reloading) {
      missed = Math.max(missed, ...events.map((e) => e.sequence));
      return;
    }
    const next = project(projection, events);
    if (next.gapAfter !== null) void reload();
    else if (next !== projection) {
      projection = next;
      for (const s of subscribers) s.onEvents(next, events, latest);
    }
  });

  const onMessage = (sequence: number, event?: EventEnvelope) => {
    latest = Math.max(latest, sequence);
    if (reloading) missed = Math.max(missed, sequence);
    else if (event === undefined) {
      // The stored events include everything the batch still holds.
      batch.cancel();
      void reload();
    } else batch.push(event);
  };

  void reload();
  return {
    subscribers,
    greet(subscriber) {
      if (failed) subscriber.onFailed?.();
      else if (projection !== null) subscriber.onLoad(projection, latest);
    },
    close() {
      clearTimeout(retry);
      batch.cancel();
      controller.abort();
    },
  };
}

/**
 * Follow a run's events. The first subscriber opens the source and sets its retry pause; the
 * last one to leave closes it. Returns the unsubscribe function.
 */
export function subscribeRun(
  runId: string,
  subscriber: RunSubscriber,
  fetchFn: typeof fetch = fetch,
  retryMs: number = RETRY_MS,
): () => void {
  let runs = sources.get(fetchFn);
  if (runs === undefined) sources.set(fetchFn, (runs = new Map()));
  let source = runs.get(runId);
  if (source === undefined) {
    source = openSource(runId, fetchFn, retryMs);
    runs.set(runId, source);
  }
  source.subscribers.add(subscriber);
  source.greet(subscriber);
  return () => {
    source.subscribers.delete(subscriber);
    if (source.subscribers.size > 0 || runs.get(runId) !== source) return;
    runs.delete(runId);
    source.close();
  };
}
