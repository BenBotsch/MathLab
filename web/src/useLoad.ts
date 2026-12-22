import { useEffect, useMemo, useRef, useState } from "react";

export interface Loaded<T> {
  /** Last answer for the current key; kept while `reload` runs and when it fails. */
  data: T | undefined;
  /** Why the latest request failed; cleared by a new key and by `reload`, not by a new `version`. */
  error: unknown;
  loading: boolean;
  /** Ask again for the same key. */
  reload: () => void;
}

interface Request {
  fetchFn: typeof fetch;
  key: string;
  attempt: number;
}

/** `fetchFn` whose requests also end when `cancel` aborts; a signal of the caller still works. */
function abortable(fetchFn: typeof fetch, cancel: AbortSignal): typeof fetch {
  return (input, init) => {
    // One controller per call: a time limit of one request must not end its siblings.
    const call = new AbortController();
    for (const signal of [cancel, init?.signal]) {
      if (signal?.aborted) call.abort();
      signal?.addEventListener("abort", () => call.abort(), { once: true });
    }
    return fetchFn(input, { ...init, signal: call.signal });
  };
}

/**
 * Loading, error, data, cancellation and retry of one read (F-26.19). `load` runs when `key` or
 * `fetchFn` changes and on `reload`; `key` names everything `load` depends on, and `null` loads
 * nothing. It has to send its requests through the function it is given: they are aborted as
 * soon as their answer is no longer wanted, on a new key and on unmount. A new `version` asks
 * again like `reload`: the answer of the same key stays visible meanwhile.
 */
export function useLoad<T>(
  load: (fetchFn: typeof fetch) => Promise<T>,
  fetchFn: typeof fetch,
  key: string | null,
  version = 0,
): Loaded<T> {
  const [attempt, setAttempt] = useState(0);
  // A new object for every run of `load`, so an earlier answer is told apart from the current one.
  const request = useMemo(
    () => (key === null ? null : { fetchFn, key, attempt, version }),
    [fetchFn, key, attempt, version],
  );
  const [result, setResult] = useState<{
    request: Request;
    data?: T;
    error?: unknown;
  } | null>(null);
  const latest = useRef(load);
  // Declared before the loading effect, so that one calls the `load` of the same render.
  useEffect(() => {
    latest.current = load;
  });

  useEffect(() => {
    if (request === null) return;
    const controller = new AbortController();
    const { signal } = controller;
    latest.current(abortable(request.fetchFn, signal)).then(
      (data) => {
        if (!signal.aborted) setResult({ request, data });
      },
      (error: unknown) => {
        if (signal.aborted) return;
        setResult((last) =>
          last?.request.key === request.key &&
          last.request.fetchFn === request.fetchFn &&
          last.data !== undefined
            ? { request, data: last.data, error }
            : { request, error },
        );
      },
    );
    return () => controller.abort();
  }, [request]);

  const known =
    result?.request.key === key && result.request.fetchFn === fetchFn;
  const settled = result?.request === request;
  // A refetch for a new `version` keeps the error on screen until it has its own answer.
  const failureStands =
    settled || (known && result.request.attempt === request?.attempt);
  return {
    data: known ? result.data : undefined,
    error: failureStands ? result?.error : undefined,
    loading: request !== null && !settled,
    reload: () => setAttempt((n) => n + 1),
  };
}
