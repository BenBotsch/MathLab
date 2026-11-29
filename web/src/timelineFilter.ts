import type { EventEnvelope } from "./api";
import { describeEvent, type Severity } from "./timeline";

/** Verification status an event states about a step or lemma; `null` if it states none. */
export type EventVerification = "OPEN" | "VERIFIED" | "REJECTED";

/**
 * The nine filters of UI §8.3 and the full-text search (F-19.02). An empty value means "any";
 * set values combine with AND.
 */
export interface TimelineFilter {
  readonly agentId: string;
  readonly type: string;
  readonly severity: Severity | "";
  readonly proofNode: string;
  /** Inclusive bounds as `datetime-local` values (local time), or empty. */
  readonly from: string;
  readonly to: string;
  readonly verification: EventVerification | "";
  readonly method: string;
  readonly model: string;
  readonly failureCode: string;
  readonly text: string;
}

export const EMPTY_FILTER: TimelineFilter = {
  agentId: "",
  type: "",
  severity: "",
  proofNode: "",
  from: "",
  to: "",
  verification: "",
  method: "",
  model: "",
  failureCode: "",
  text: "",
};

const str = (value: unknown): string | null =>
  typeof value === "string" && value !== "" ? value : null;

/**
 * Verification status of an event. `VERIFIED` needs the checker's `verification_result_id`
 * (invariant "Kein VERIFIED ohne Prüfnachweis"); an event without one states nothing.
 */
export function verificationOf(event: EventEnvelope): EventVerification | null {
  switch (event.type) {
    case "proof.step.proposed":
      return "OPEN";
    case "proof.step.verified":
    case "lemma.verified":
    case "proof.completed":
      return str(event.payload.verification_result_id) ? "VERIFIED" : null;
    case "proof.step.rejected":
    case "proof.verification.failed":
      return "REJECTED";
    default:
      return null;
  }
}

/** Proof node of an event: the envelope's, else a `proof_node_id` in the payload. */
export function proofNodeOf(event: EventEnvelope): string | null {
  return str(event.proof_node_id) ?? str(event.payload.proof_node_id);
}

/** Method of an event: `strategy.selected` and the method of a reported agent message. */
export function methodOf(event: EventEnvelope): string | null {
  const message = event.payload.message;
  return (
    str(event.payload.method) ??
    (message !== null && typeof message === "object"
      ? str((message as Record<string, unknown>).method)
      : null)
  );
}

/** Failure class of ARCH §9.3 an event carries, e.g. of a rejected step. */
export function failureCodeOf(event: EventEnvelope): string | null {
  return str(event.payload.failure_code);
}

/**
 * Model of each agent from its last `agent.started`. An event gets the model of its agent, so
 * the model filter finds every event an agent wrote with that model.
 */
export function modelsOfAgents(
  events: readonly EventEnvelope[],
): Map<string, string> {
  const models = new Map<string, string>();
  for (const e of events) {
    const agent = str(e.payload.agent_id) ?? e.agent_id;
    const model = str(e.payload.model);
    if (e.type === "agent.started" && agent && model) models.set(agent, model);
  }
  return models;
}

/** `datetime-local` value as epoch milliseconds; `null` if empty or invalid. */
function bound(value: string): number | null {
  if (value === "") return null;
  const ms = new Date(value).getTime();
  return Number.isNaN(ms) ? null : ms;
}

/** Events that satisfy every set filter of `filter`, in the given order. */
export function filterEvents(
  events: readonly EventEnvelope[],
  filter: TimelineFilter,
): EventEnvelope[] {
  const models = modelsOfAgents(events);
  const from = bound(filter.from);
  // `datetime-local` has minute precision; the upper bound includes its whole minute.
  const toStart = bound(filter.to);
  const to = toStart === null ? null : toStart + 60_000 - 1;
  const needle = filter.text.trim().toLowerCase();
  return events.filter((e) => {
    if (filter.agentId && e.agent_id !== filter.agentId) return false;
    if (filter.type && e.type !== filter.type) return false;
    if (filter.severity && describeEvent(e).severity !== filter.severity)
      return false;
    if (filter.proofNode && proofNodeOf(e) !== filter.proofNode) return false;
    if (from !== null || to !== null) {
      const at = Date.parse(e.timestamp);
      if (Number.isNaN(at)) return false;
      if (from !== null && at < from) return false;
      if (to !== null && at > to) return false;
    }
    if (filter.verification && verificationOf(e) !== filter.verification)
      return false;
    if (filter.method && methodOf(e) !== filter.method) return false;
    if (
      filter.model &&
      (!e.agent_id || models.get(e.agent_id) !== filter.model)
    )
      return false;
    if (filter.failureCode && failureCodeOf(e) !== filter.failureCode)
      return false;
    if (needle) {
      const haystack = [
        e.type,
        e.agent_id ?? "",
        describeEvent(e).text,
        JSON.stringify(e.payload),
      ]
        .join(" ")
        .toLowerCase();
      if (!haystack.includes(needle)) return false;
    }
    return true;
  });
}

/** Values present in `events` for each choice filter, sorted, as options of the filter bar. */
export interface FilterOptions {
  readonly agentId: readonly string[];
  readonly type: readonly string[];
  readonly proofNode: readonly string[];
  readonly method: readonly string[];
  readonly model: readonly string[];
  readonly failureCode: readonly string[];
}

export function filterOptions(events: readonly EventEnvelope[]): FilterOptions {
  const collect = (pick: (e: EventEnvelope) => string | null | undefined) =>
    [...new Set(events.map(pick).filter((v): v is string => !!v))].sort();
  return {
    agentId: collect((e) => e.agent_id),
    type: collect((e) => e.type),
    proofNode: collect(proofNodeOf),
    method: collect(methodOf),
    model: [...new Set(modelsOfAgents(events).values())].sort(),
    failureCode: collect(failureCodeOf),
  };
}
