// Feedback that is not tied to one control (F-15.29): the API layer publishes, the shell shows.

export interface NoticeInput {
  readonly kind: "success" | "error";
  readonly text: string;
  /** Identifies the request on the server; shown after the text. */
  readonly traceId?: string | null;
  /** The view can be loaded again to repeat the request. */
  readonly retry?: boolean;
}

type Listener = (notice: NoticeInput) => void;

const listeners = new Set<Listener>();

export function publishNotice(notice: NoticeInput): void {
  for (const listener of listeners) listener(notice);
}

export function onNotice(listener: Listener): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}
