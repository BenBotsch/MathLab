// Entries of the console (F-19.05): technical logs and tool output that the event bus moved to
// the artifact store (F-14.06). Events carry only `sha256:<hex>` references; the console loads
// the text of an entry on demand and never executes anything.

import type { EventEnvelope } from "./api";

/** Format of an artifact reference, as in `REF_PATTERN` of `mathlab.storage.artifacts`. */
const ARTIFACT_REF = /^sha256:[0-9a-f]{64}$/;

export interface ConsoleEntry {
  /** Unique per event and field, e.g. `e7/log`. */
  key: string;
  event: EventEnvelope;
  /** Payload field or `verification_artifact_id`. */
  field: string;
  ref: string;
}

export function isArtifactRef(value: unknown): value is string {
  return typeof value === "string" && ARTIFACT_REF.test(value);
}

/**
 * Artifact references of the events in sequence order. Fields named `*_hash` are content hashes
 * of a statement and not stored artifacts, so they are left out.
 */
export function consoleEntries(
  events: readonly EventEnvelope[],
): ConsoleEntry[] {
  const entries: ConsoleEntry[] = [];
  const sorted = [...events].sort((a, b) => a.sequence - b.sequence);
  for (const event of sorted) {
    for (const [field, value] of Object.entries(event.payload)) {
      if (!field.endsWith("_hash") && isArtifactRef(value))
        entries.push({
          key: `${event.event_id}/${field}`,
          event,
          field,
          ref: value,
        });
    }
    const ref = event.verification_artifact_id;
    if (isArtifactRef(ref))
      entries.push({
        key: `${event.event_id}/verification_artifact_id`,
        event,
        field: "verification_artifact_id",
        ref,
      });
  }
  return entries;
}

/** Lines of a loaded log; a trailing line break does not add an empty line. */
export function logLines(text: string): string[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  if (lines.length > 1 && lines[lines.length - 1] === "") lines.pop();
  return lines;
}
