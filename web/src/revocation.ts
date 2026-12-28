// What a log still says after `proof.verification.revoked` (F-04.29). The log is append-only, so
// the verdict events stay in it. The projection renames them, keeping their sequence: no view
// reads a `….withdrawn` type as a verdict, and the timeline still shows that it happened.
import type { EventEnvelope } from "./api";

export const REVOKED_TYPE = "proof.verification.revoked";
export const WITHDRAWN_SUFFIX = ".withdrawn";

type Payload = Record<string, unknown>;

const PROVEN = ["FORMALLY_VERIFIED", "PARTIALLY_PROVEN"];

/** Result the event calls verified; `null` if it claims none. As `claimed_result` on the server. */
function claimedResult({ type, payload }: EventEnvelope): string | null {
  const id = payload["verification_result_id"];
  if (typeof id !== "string") return null;
  switch (type) {
    case "proof.step.verified":
    case "lemma.verified":
    case "proof.completed":
    case "symbolic.reconstruction.completed":
      return id;
    case "counterexample.checked":
      return payload["verification_status"] === "VERIFIED" ? id : null;
    case "hypothesis.level.changed":
      return PROVEN.includes(String(payload["to_level"])) ? id : null;
    default:
      return null;
  }
}

/** The verification results `events` withdraw. */
export function revokedResults(
  events: readonly EventEnvelope[],
): ReadonlySet<string> {
  const found = new Set<string>();
  for (const event of events) {
    const id = event.payload["verification_result_id"];
    if (event.type === REVOKED_TYPE && typeof id === "string") found.add(id);
  }
  return found;
}

/** An agent message with the parts that cite a withdrawn result counted as unresolved. */
function downgraded(
  event: EventEnvelope,
  revoked: ReadonlySet<string>,
): EventEnvelope {
  const message = event.payload["message"] as Payload | undefined;
  const ids = (message?.["verification_result_ids"] ?? {}) as Payload;
  const verification = { ...((message?.["verification"] ?? {}) as Payload) };
  let changed = false;
  for (const [part, id] of Object.entries(ids)) {
    if (!revoked.has(String(id)) || verification[part] !== "VERIFIED") continue;
    verification[part] = "UNRESOLVED";
    changed = true;
  }
  if (!changed) return event;
  return {
    ...event,
    payload: { ...event.payload, message: { ...message, verification } },
  };
}

/** `events` with the verdicts of the `revoked` results renamed. */
export function withdraw(
  events: readonly EventEnvelope[],
  revoked: ReadonlySet<string>,
): EventEnvelope[] {
  return events.map((event) => {
    if (event.type === "agent.result.reported")
      return downgraded(event, revoked);
    const result = claimedResult(event);
    return result !== null && revoked.has(result)
      ? { ...event, type: `${event.type}${WITHDRAWN_SUFFIX}` }
      : event;
  });
}
