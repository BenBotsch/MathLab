// One German label per status value (F-15.30). The status spaces stay separate types (glossary);
// equal words mean the same in each of them. Node status: `NodeStatusBadge`, agents: `agents.ts`.

import type { RunStatus, VerificationStatus } from "./api";
import type { components } from "./generated/api-schema";

export const RUN_STATUS_LABEL: Readonly<Record<RunStatus, string>> = {
  RUNNING: "Läuft",
  PAUSED: "Pausiert",
  COMPLETED: "Abgeschlossen",
  FAILED: "Fehlgeschlagen",
  CANCELLED: "Abgebrochen",
};

export const VERIFICATION_STATUS_LABEL: Readonly<
  Record<VerificationStatus, string>
> = {
  VERIFIED: "Verifiziert",
  OPEN: "Offen",
  REJECTED: "Abgelehnt",
};

export const TRUST_LEVEL_LABEL: Readonly<
  Record<components["schemas"]["TrustLevel"], string>
> = {
  VERIFIED: "Verifiziert",
  PLAUSIBLE: "Plausibel",
  SIMILAR: "Ähnlich",
};

/** Result an agent reported; says nothing about formal validity (`AgentResultStatus`). */
const RESULT_STATUS_LABEL: Readonly<Record<string, string>> = {
  SUCCESS: "Erfolgreich",
  PARTIAL_SUCCESS: "Teilweise erfolgreich",
  FAILURE: "Fehlgeschlagen",
};

/** A status from an event payload: an unknown value stays as stored. */
export function labelOf(
  labels: Readonly<Record<string, string>>,
  value: string,
): string {
  return Object.hasOwn(labels, value) ? labels[value]! : value;
}

export const resultStatusLabel = (value: string): string =>
  labelOf(RESULT_STATUS_LABEL, value);
