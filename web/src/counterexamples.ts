// Viewmodel of the counterexamples of a run (UI §11.2; F-21.10).
//
// `counterexample.found` is a candidate: an engine computed that the assignment violates the
// statement. Only `counterexample.checked` with the result of the formal checker settles it.
// Counterexamples recorded before F-21.10 have no machine-readable conditions; they cannot be
// exported, because nothing would tell what their assignment violates.

import type { EventEnvelope } from "./api";

export interface Conditions {
  readonly variables: readonly {
    readonly symbol: string;
    readonly domain: string;
  }[];
  readonly hypotheses: readonly string[];
  readonly claim: string;
}

export interface CounterexampleInfo {
  readonly id: string;
  readonly runId: string;
  readonly timestamp: string;
  /** The formal statement it falsifies. */
  readonly statementId: string;
  /** Variable and exact value, in the order of the conditions. */
  readonly assignment: readonly (readonly [string, string])[];
  readonly description: string;
  /** `null` if they were not recorded. */
  readonly conditions: Conditions | null;
  /** Engine that found it, as `tool@version`; `null` if not recorded. */
  readonly source: string | null;
  /** The simulation that sampled it; `null` if another method found it. */
  readonly simulationId: string | null;
  /** From `counterexample.checked`; `null` while the formal check is outstanding. */
  readonly check: "VERIFIED" | "REJECTED" | null;
}

const record = (value: unknown): Record<string, unknown> | null =>
  value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;

function conditionsOf(value: unknown): Conditions | null {
  const c = record(value);
  if (c === null || typeof c.claim !== "string") return null;
  const variables = (Array.isArray(c.variables) ? c.variables : []).flatMap(
    (v) => {
      const { symbol, domain } = record(v) ?? {};
      return typeof symbol === "string" && typeof domain === "string"
        ? [{ symbol, domain }]
        : [];
    },
  );
  const hypotheses = (Array.isArray(c.hypotheses) ? c.hypotheses : []).filter(
    (h): h is string => typeof h === "string",
  );
  return { variables, hypotheses, claim: c.claim };
}

/** Exact text of a value. JSON.parse rounds large integers; only the export has them exactly. */
function valueText(value: unknown): string {
  if (typeof value === "string") return value;
  const text = JSON.stringify(value);
  return typeof value === "number" && !Number.isSafeInteger(value)
    ? `${text} (gerundet, exakt im Export)`
    : text;
}

function assignmentOf(
  value: unknown,
  conditions: Conditions | null,
): (readonly [string, string])[] {
  const order = conditions?.variables.map((v) => v.symbol) ?? [];
  const rank = (name: string) =>
    order.includes(name) ? order.indexOf(name) : order.length;
  return Object.entries(record(value) ?? {})
    .map(([name, v]) => [name, valueText(v)] as const)
    .sort(([a], [b]) => rank(a) - rank(b));
}

/** Counterexamples of a run in event order; a repeated ID keeps its first event. */
export function counterexamplesOf(
  events: readonly EventEnvelope[],
): CounterexampleInfo[] {
  const checks = new Map<string, "VERIFIED" | "REJECTED">();
  const found = new Map<string, Omit<CounterexampleInfo, "check">>();
  for (const { type, payload: p, run_id, timestamp } of events) {
    const id = p["counterexample_id"];
    if (typeof id !== "string") continue;
    if (type === "counterexample.checked") {
      const status = p["verification_status"];
      if (status === "VERIFIED" || status === "REJECTED")
        checks.set(id, status);
    } else if (type === "counterexample.found") {
      const statementId = p["formal_statement_id"];
      if (typeof statementId !== "string" || found.has(id)) continue;
      const conditions = conditionsOf(p["conditions"]);
      const source = record(p["source"]);
      const identifier =
        typeof source?.identifier === "string" ? source.identifier : null;
      // A simulation is named as `tool@version#run id`.
      const [tool = null, simulation = null] = identifier?.split("#") ?? [];
      found.set(id, {
        id,
        runId: run_id,
        timestamp,
        statementId,
        assignment: assignmentOf(p["assignment"], conditions),
        description:
          typeof p["description"] === "string" ? p["description"] : "",
        conditions,
        source: tool,
        simulationId: source?.kind === "SIMULATION" ? simulation : null,
      });
    }
  }
  return [...found.values()].map((c) => ({
    ...c,
    check: checks.get(c.id) ?? null,
  }));
}
