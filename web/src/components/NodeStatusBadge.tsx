import type { ReactElement } from "react";
import { STATUS_ROLE, type NodeStatus } from "../theme/tokens";

/** German label of each node status; the API value stays in `data-status`. */
export const STATUS_LABEL: Record<NodeStatus, string> = {
  VERIFIED: "Verifiziert",
  RUNNING: "Läuft",
  WAITING: "Wartet",
  FAILED: "Fehlgeschlagen",
  CONJECTURED: "Vermutung",
  ABANDONED: "Aufgegeben",
  REFUTED: "Widerlegt",
};

/**
 * Icon shapes of UI §4.3 on a 16×16 grid: check, spinner, clock, cross, light bulb, archive box
 * and counterexample (a crossed-out circle). Each shape differs, so no status relies on colour.
 */
const ICONS: Record<NodeStatus, ReactElement> = {
  VERIFIED: <path d="M3 8.5l3 3 7-7" />,
  RUNNING: <path className="spin" d="M8 2a6 6 0 1 1-6 6" />,
  WAITING: (
    <>
      <circle cx="8" cy="8" r="6" />
      <path d="M8 4.5V8l2.5 1.5" />
    </>
  ),
  FAILED: <path d="M4 4l8 8M12 4l-8 8" />,
  CONJECTURED: (
    <>
      <path d="M5.5 10.5a4 4 0 1 1 5 0V12h-5z" />
      <path d="M6 14h4" />
    </>
  ),
  ABANDONED: (
    <>
      <path d="M2 3h12v3H2z" />
      <path d="M3 6v7h10V6M6.5 9h3" />
    </>
  ),
  REFUTED: (
    <>
      <circle cx="8" cy="8" r="6" />
      <path d="M3.8 12.2l8.4-8.4" />
    </>
  ),
};

/** Status of a proof node with visible label and icon (UI §4.3; F-15.06). */
export function NodeStatusBadge({ status }: { status: NodeStatus }) {
  return (
    <span
      className="status-badge"
      data-status={status}
      data-role={STATUS_ROLE[status]}
    >
      <svg
        className="status-icon"
        viewBox="0 0 16 16"
        aria-hidden="true"
        focusable="false"
      >
        {ICONS[status]}
      </svg>
      <span>{STATUS_LABEL[status]}</span>
    </span>
  );
}
