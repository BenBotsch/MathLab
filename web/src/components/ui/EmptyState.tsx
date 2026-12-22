import type { ReactNode } from "react";

/** Says that there is nothing to show (F-26.20). */
export function EmptyState({ children }: { children: ReactNode }) {
  return <p className="placeholder">{children}</p>;
}
