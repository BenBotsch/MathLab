// Viewmodel of the hypothesis inspector (UI §7.2; F-17.08).
//
// A hypothesis comes from `hypothesis.created`: wording, epistemic level, the simulation runs
// that motivated it and their findings. `simulation.sample.received` adds the sampled cases of
// those runs. All of this is empirical evidence and stays at its level (CONJECTURED or
// NUMERICALLY_SUPPORTED); nothing here makes it a proof. `hypothesis.formalized` (F-17.14) links a
// hypothesis to its formal statement, domains and related theorems; counterexamples belong to it
// through `formal_statement_id` of `counterexample.found`. Without such an event the parts stay
// "not recorded" instead of being guessed from other objects of the run.

import type { EventEnvelope } from "./api";

export type HypothesisLevel = "CONJECTURED" | "NUMERICALLY_SUPPORTED";

export const LEVEL_LABEL: Record<HypothesisLevel, string> = {
  CONJECTURED: "Vermutung",
  NUMERICALLY_SUPPORTED: "Numerisch gestützt",
};

export interface SimulationEvidence {
  readonly runId: string;
  /** Number of samples received from this simulation run. */
  readonly samples: number;
}

export interface FormalStatementInfo {
  readonly statementId: string;
  readonly leanCode: string;
  /** Variable domains as `symbol: domain`. */
  readonly domains: readonly string[];
  readonly preconditions: readonly string[];
}

export interface CounterexampleInfo {
  readonly id: string;
  readonly description: string;
  /** From `counterexample.checked`; absent while the exact check is outstanding. */
  readonly check: "VERIFIED" | "REJECTED" | null;
}

export interface RelatedTheoremInfo {
  readonly name: string;
  readonly relation: string;
  /** `library@version`, or null for a theorem outside a versioned library. */
  readonly library: string | null;
}

export interface HypothesisInfo {
  readonly id: string;
  readonly statement: string;
  readonly level: HypothesisLevel;
  readonly sequence: number;
  readonly simulations: readonly SimulationEvidence[];
  /** Findings as label and text, in payload order. */
  readonly findings: readonly (readonly [string, string])[];
  /**
   * Formal obligations still open. A hypothesis is never above NUMERICALLY_SUPPORTED, so its
   * formalisation and a checked proof are always open; nothing else is known from events.
   */
  readonly obligations: readonly string[];
  /** Null until `hypothesis.formalized` is recorded. */
  readonly formal: FormalStatementInfo | null;
  readonly counterexamples: readonly CounterexampleInfo[];
  readonly theorems: readonly RelatedTheoremInfo[];
}

export const RELATION_LABEL: Record<string, string> = {
  IMPLIES: "folgt aus der Hypothese",
  IMPLIED_BY: "impliziert die Hypothese",
  SPECIAL_CASE: "Spezialfall",
  GENERALIZATION: "Verallgemeinerung",
  RELATED: "verwandt",
};

export const FORMALIZATION_OBLIGATION = "Formalisierung als Lean-Aussage";
export const PROOF_OBLIGATION = "Formaler Beweis mit Prüfnachweis";
export const OPEN_OBLIGATIONS = [
  FORMALIZATION_OBLIGATION,
  PROOF_OBLIGATION,
] as const;

const strings = (value: unknown): string[] =>
  Array.isArray(value)
    ? value.filter((v): v is string => typeof v === "string")
    : [];

const record = (value: unknown): Record<string, unknown> | null =>
  value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;

function formalOf(p: Record<string, unknown>): FormalStatementInfo | null {
  const statementId = p["formal_statement_id"];
  const leanCode = p["lean_code"];
  if (typeof statementId !== "string" || typeof leanCode !== "string")
    return null;
  const domains = (Array.isArray(p["domains"]) ? p["domains"] : []).flatMap(
    (d) => {
      const r = record(d);
      return r &&
        typeof r["symbol"] === "string" &&
        typeof r["domain"] === "string"
        ? [`${r["symbol"]}: ${r["domain"]}`]
        : [];
    },
  );
  return {
    statementId,
    leanCode,
    domains,
    preconditions: strings(p["preconditions"]),
  };
}

function theoremsOf(p: Record<string, unknown>): RelatedTheoremInfo[] {
  return (
    Array.isArray(p["related_theorems"]) ? p["related_theorems"] : []
  ).flatMap((t) => {
    const r = record(t);
    if (!r || typeof r["name"] !== "string") return [];
    const ref = record(r["reference"]);
    return [
      {
        name: r["name"],
        relation: typeof r["relation"] === "string" ? r["relation"] : "RELATED",
        library:
          ref && typeof ref["library"] === "string"
            ? `${ref["library"]}@${String(ref["library_version"])}`
            : null,
      },
    ];
  });
}

const show = (value: unknown): string =>
  typeof value === "string" ? value : JSON.stringify(value);

/** Hypotheses of a run in event order; a repeated `hypothesis_id` keeps its first event. */
export function hypothesesOf(
  events: readonly EventEnvelope[],
): HypothesisInfo[] {
  const samples = new Map<string, number>();
  for (const e of events)
    if (e.type === "simulation.sample.received") {
      const run = e.payload["simulation_run_id"];
      if (typeof run === "string")
        samples.set(run, (samples.get(run) ?? 0) + 1);
    }
  const formal = new Map<string, Record<string, unknown>>();
  const verified = new Set<string>();
  const checks = new Map<string, "VERIFIED" | "REJECTED">();
  const counterexamples = new Map<string, CounterexampleInfo[]>();
  for (const e of events) {
    const p = e.payload;
    if (e.type === "hypothesis.formalized") {
      const id = p["hypothesis_id"];
      if (typeof id === "string" && !formal.has(id)) formal.set(id, p);
    } else if (e.type === "hypothesis.level.changed") {
      // Only a recorded checker result makes a hypothesis formally verified.
      const id = p["hypothesis_id"];
      if (
        typeof id === "string" &&
        p["to_level"] === "FORMALLY_VERIFIED" &&
        typeof p["verification_result_id"] === "string"
      )
        verified.add(id);
    } else if (e.type === "counterexample.checked") {
      const id = p["counterexample_id"];
      const status = p["verification_status"];
      if (
        typeof id === "string" &&
        (status === "VERIFIED" || status === "REJECTED")
      )
        checks.set(id, status);
    } else if (e.type === "counterexample.found") {
      const id = p["counterexample_id"];
      const statement = p["formal_statement_id"];
      if (typeof id !== "string" || typeof statement !== "string") continue;
      const list = counterexamples.get(statement) ?? [];
      if (!list.some((c) => c.id === id))
        list.push({
          id,
          description:
            typeof p["description"] === "string" ? p["description"] : "",
          check: null,
        });
      counterexamples.set(statement, list);
    }
  }
  const seen = new Set<string>();
  const found: HypothesisInfo[] = [];
  for (const e of events) {
    if (e.type !== "hypothesis.created") continue;
    const p = e.payload;
    const id = p["hypothesis_id"];
    const statement = p["statement"];
    if (typeof id !== "string" || typeof statement !== "string" || seen.has(id))
      continue;
    seen.add(id);
    const runs = Array.isArray(p["simulation_run_ids"])
      ? p["simulation_run_ids"].filter(
          (r): r is string => typeof r === "string",
        )
      : [];
    const findings =
      p["findings"] !== null && typeof p["findings"] === "object"
        ? Object.entries(p["findings"] as Record<string, unknown>).map(
            ([k, v]) => [k, show(v)] as const,
          )
        : [];
    const formalPayload = formal.get(id);
    const statementInfo = formalPayload ? formalOf(formalPayload) : null;
    const open: string[] = [];
    if (!statementInfo) open.push(FORMALIZATION_OBLIGATION);
    if (!verified.has(id)) open.push(PROOF_OBLIGATION);
    found.push({
      id,
      statement,
      level:
        p["epistemic_level"] === "NUMERICALLY_SUPPORTED"
          ? "NUMERICALLY_SUPPORTED"
          : "CONJECTURED",
      sequence: e.sequence,
      simulations: runs.map((runId) => ({
        runId,
        samples: samples.get(runId) ?? 0,
      })),
      findings,
      obligations: open,
      formal: statementInfo,
      counterexamples: statementInfo
        ? (counterexamples.get(statementInfo.statementId) ?? []).map((c) => ({
            ...c,
            check: checks.get(c.id) ?? null,
          }))
        : [],
      theorems: formalPayload ? theoremsOf(formalPayload) : [],
    });
  }
  return found;
}
