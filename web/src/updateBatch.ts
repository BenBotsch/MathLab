// Aggregates UI updates at a high event rate (UI §18.1; F-16.12). Only the screen is batched:
// the caller keeps every event it receives, so nothing is dropped, only shown less often.

/** Time between two screen updates while events keep arriving: at most four per second. */
export const UPDATE_INTERVAL_MS = 250;

export interface Batcher<T> {
  /** Hand over one item; it reaches `onFlush` now or at the end of the current interval. */
  push(item: T): void;
  /** Discard the items not yet delivered, for example because the view is gone. */
  cancel(): void;
}

/**
 * Delivers items to `onFlush` in batches, in arrival order. The first item after a quiet period
 * goes out at once, so a slow stream still updates the view without delay. Items that arrive within
 * `intervalMs` of the last delivery wait and go out together when the interval ends, so the
 * number of deliveries stays at or below `1 + elapsed / intervalMs`, however many items arrive.
 */
export function createBatcher<T>(
  onFlush: (items: readonly T[]) => void,
  intervalMs: number = UPDATE_INTERVAL_MS,
): Batcher<T> {
  let waiting: T[] = [];
  let timer: ReturnType<typeof setTimeout> | null = null;

  const openInterval = () => {
    timer = setTimeout(() => {
      timer = null;
      if (waiting.length === 0) return;
      const items = waiting;
      waiting = [];
      openInterval();
      onFlush(items);
    }, intervalMs);
  };

  return {
    push(item) {
      if (timer !== null) {
        waiting.push(item);
        return;
      }
      openInterval();
      onFlush([item]);
    },
    cancel() {
      waiting = [];
      if (timer !== null) clearTimeout(timer);
      timer = null;
    },
  };
}
