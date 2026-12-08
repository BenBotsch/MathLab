import type { EventEnvelope } from "./api";
import { verificationOf } from "./timelineFilter";

/** Views of the timeline (UI §8.2; F-19.03). */
export type TimelineViewKind =
  | "chronological"
  | "agent"
  | "branch"
  | "verification"
  | "tool";

export const TIMELINE_VIEWS: readonly (readonly [TimelineViewKind, string])[] =
  [
    ["chronological", "Chronologisch"],
    ["agent", "Nach Agent"],
    ["branch", "Nach Suchzweig"],
    ["verification", "Nach Verifikation"],
    ["tool", "Nach Tool"],
  ];

const VERIFICATION_LABEL = {
  OPEN: "Offen",
  VERIFIED: "Verifiziert",
  REJECTED: "Abgelehnt",
} as const;

/** Tool families of UI §8.2, recognised in the tool name; other tools keep their name. */
const TOOL_FAMILIES: readonly (readonly [RegExp, string])[] = [
  [/lean/i, "Lean"],
  [/smt|z3|cvc/i, "SMT"],
  [/sympy|sage|cas\b|symbolic/i, "CAS"],
  [/simulat/i, "Simulation"],
  [/database|\bdb\b|sql|oeis|lmfdb/i, "Datenbank"],
];

function toolOf(event: EventEnvelope): string | null {
  const tool = event.payload.tool;
  if (typeof tool === "string" && tool !== "")
    return TOOL_FAMILIES.find(([pattern]) => pattern.test(tool))?.[1] ?? tool;
  if (event.type === "symbolic.calculation.completed") return "CAS";
  if (event.type === "simulation.sample.received") return "Simulation";
  // The formal checker is Lean; only its results carry a verification status.
  return verificationOf(event) === null ? null : "Lean";
}

/**
 * Lane of `event` in `view`; `null` if the event has no lane there (e.g. no agent). In the
 * chronological view every event lies in one lane.
 */
export function laneOf(
  view: TimelineViewKind,
  event: EventEnvelope,
): string | null {
  switch (view) {
    case "chronological":
      return "Alle";
    case "agent":
      return event.agent_id ?? null;
    case "branch": {
      const branch = event.payload.branch_id;
      return typeof branch === "string" && branch !== "" ? branch : null;
    }
    case "verification": {
      const status = verificationOf(event);
      return status === null ? null : VERIFICATION_LABEL[status];
    }
    case "tool":
      return toolOf(event);
  }
}

export interface Lane {
  readonly key: string;
  readonly events: readonly EventEnvelope[];
}

/**
 * Swimlanes of `events` in `view`, in order of their first event. Each lane keeps the order of
 * `events`, so a lane equals the chronological view filtered to that lane.
 */
export function lanes(
  view: TimelineViewKind,
  events: readonly EventEnvelope[],
): Lane[] {
  const byKey = new Map<string, EventEnvelope[]>();
  for (const event of events) {
    const key = laneOf(view, event);
    if (key === null) continue;
    const lane = byKey.get(key);
    if (lane) lane.push(event);
    else byKey.set(key, [event]);
  }
  return [...byKey].map(([key, laneEvents]) => ({ key, events: laneEvents }));
}
