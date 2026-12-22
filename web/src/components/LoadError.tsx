import type { ReactNode } from "react";

/** A read that failed: what happened, and a way to ask again (F-26.19). */
export function LoadError({
  children,
  onRetry,
}: {
  children: ReactNode;
  onRetry: () => void;
}) {
  return (
    <div className="load-error">
      <p role="alert">{children}</p>
      <button type="button" onClick={onRetry}>
        Erneut laden
      </button>
    </div>
  );
}
