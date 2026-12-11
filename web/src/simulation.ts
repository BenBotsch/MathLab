// Viewmodel of the simulation workspace (UI §11.2, §11.3; F-21.04).
//
// `simulation.run.completed` carries settings and findings of a simulation,
// `simulation.sample.received` its reported samples. Both are numerical evidence: nothing here is
// symbolic or formally checked. Simulations recorded before F-21.04 have samples only; their
// settings are `null` and shown as not recorded.

import type { EventEnvelope } from "./api";
import { hypothesesOf, type HypothesisInfo } from "./hypothesis";

export interface SimulationSettings {
  readonly experiment: string;
  readonly parameters: Readonly<Record<string, unknown>>;
  readonly seed: number | null;
  readonly precision: string | null;
  readonly tolerance: number | null;
  readonly toolVersion: string | null;
  /** `null` if no model requested the simulation. */
  readonly modelVersion: string | null;
}

export interface Sample {
  readonly index: number;
  readonly point: Readonly<Record<string, number>>;
  /** `null` if the value is not finite. */
  readonly value: number | null;
  readonly compare: number | null;
  readonly roots: readonly number[] | null;
  /** The sample violates the tested claim; a candidate, not a checked counterexample. */
  readonly violates: boolean;
}

export type MarkKind = "critical" | "sign-change" | "discontinuity";

/** Interval of the varied parameter in which something happens. */
export interface Mark {
  readonly kind: MarkKind;
  readonly low: number;
  readonly high: number;
  readonly change: string | null;
}

export interface Simulation {
  readonly id: string;
  readonly runId: string;
  readonly settings: SimulationSettings | null;
  /** Version of the experiment, 1 for the first run (F-20.08); `null` without settings. */
  readonly version: number | null;
  /** The simulation this one is a changed version of; `null` for a first version. */
  readonly derivedFrom: string | null;
  /**
   * The task that produced it was a single simulation, the only kind whose parameters can be
   * changed (F-20.08). Known only from the agent's `agent.result.reported`.
   */
  readonly single: boolean;
  /** Evaluated points; more than `samples`, which are thinned. */
  readonly count: number | null;
  readonly nonFinite: number | null;
  readonly violations: number | null;
  readonly minimum: Sample | null;
  readonly maximum: Sample | null;
  /** Parameter the marks refer to. */
  readonly markParameter: string | null;
  readonly marks: readonly Mark[];
  readonly samples: readonly Sample[];
  readonly hypotheses: readonly HypothesisInfo[];
}

export type Measure = "value" | "roots" | "compare";

type Json = Record<string, unknown>;

const object = (value: unknown): Json =>
  value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Json)
    : {};
const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const num = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;
const str = (value: unknown): string | null =>
  typeof value === "string" && value !== "" ? value : null;

function sampleOf(index: number, row: Json, violates: boolean): Sample {
  const point: Record<string, number> = {};
  for (const [name, value] of Object.entries(object(row.point))) {
    const n = num(value);
    if (n !== null) point[name] = n;
  }
  return {
    index,
    point,
    value: num(row.value),
    compare: num(row.compare),
    roots: Array.isArray(row.roots)
      ? row.roots.filter((r): r is number => num(r) !== null)
      : null,
    violates,
  };
}

function extreme(value: unknown): Sample | null {
  const row = object(value);
  const index = num(row.index);
  return index === null ? null : sampleOf(index, row, false);
}

function marksOf(findings: Json): Mark[] {
  const read = (key: string, kind: MarkKind): Mark[] =>
    list(findings[key]).flatMap((entry) => {
      const e = object(entry);
      const [low, high] = list(e.between).map(num);
      if (low == null || high == null) return [];
      const [from, to] = [num(e.from), num(e.to)];
      const change = from !== null && to !== null ? `${from} → ${to}` : null;
      return [{ kind, low, high, change }];
    });
  return [
    ...read("transitions", "critical"),
    ...read("sign_changes", "sign-change"),
    ...read("discontinuities", "discontinuity"),
  ];
}

/**
 * Whether a row violates the tested claim, by the rule of `numeric_runner.py`. The listed
 * counterexamples are thinned, so a reported sample can violate the claim without being listed.
 */
function violatesClaim(row: Json, claim: Json, tolerance: number): boolean {
  if (row.match === false) return true;
  const bound = num(claim.bound);
  if (bound === null) return false;
  const value = num(row.value);
  if (value === null) return true;
  switch (claim.relation) {
    case ">":
      return !(value > bound - tolerance);
    case ">=":
      return !(value >= bound - tolerance);
    case "<":
      return !(value < bound + tolerance);
    case "<=":
      return !(value <= bound + tolerance);
    default:
      return Math.abs(value - bound) > tolerance;
  }
}

/** IDs of the simulations whose task was reported as a single simulation (`simulation` kind). */
function singleSimulations(events: readonly EventEnvelope[]): Set<string> {
  const ids = new Set<string>();
  for (const { type, payload } of events) {
    if (type !== "agent.result.reported") continue;
    const message = object(payload.message);
    if (message.method !== "experimental simulation") continue;
    for (const id of list(message.evidence_ids)) {
      const text = str(id);
      if (text !== null) ids.add(text);
    }
  }
  return ids;
}

/** Simulations of one run in event order. */
export function simulationsOf(events: readonly EventEnvelope[]): Simulation[] {
  const found = new Map<
    string,
    { runId: string; completed: Json | null; rows: Map<number, Json> }
  >();
  for (const { type, run_id, payload } of events) {
    if (
      type !== "simulation.run.completed" &&
      type !== "simulation.sample.received"
    )
      continue;
    const id = str(payload.simulation_run_id);
    if (id === null) continue;
    const entry = found.get(id) ?? {
      runId: run_id,
      completed: null,
      rows: new Map<number, Json>(),
    };
    found.set(id, entry);
    if (type === "simulation.run.completed") entry.completed ??= payload;
    else {
      const index = num(payload.sample_index);
      if (index !== null) entry.rows.set(index, object(payload.values));
    }
  }
  const hypotheses = hypothesesOf(events);
  const single = singleSimulations(events);
  return [...found].map(([id, { runId, completed, rows }]) => {
    const findings = object(completed?.findings);
    const parameters = object(completed?.parameters);
    const claim = object(parameters.claim);
    const tolerance = num(completed?.tolerance) ?? 0;
    const listed = new Set(
      list(findings.counterexamples).map((r) => num(object(r).index)),
    );
    return {
      id,
      runId,
      version: num(completed?.version),
      derivedFrom: str(completed?.derived_from),
      single: single.has(id),
      settings: completed && {
        experiment: str(completed.experiment) ?? "",
        parameters,
        seed: num(completed.seed),
        precision: str(completed.precision),
        tolerance: num(completed.tolerance),
        toolVersion: str(completed.tool_version),
        modelVersion: str(completed.model_version),
      },
      count: num(findings.count),
      nonFinite: num(findings.non_finite),
      violations: num(findings.violations),
      minimum: extreme(findings.minimum),
      maximum: extreme(findings.maximum),
      markParameter: str(parameters.parameter) ?? str(parameters.variable),
      marks: marksOf(findings),
      samples: [...rows]
        .sort(([a], [b]) => a - b)
        .map(([index, row]) =>
          sampleOf(
            index,
            row,
            listed.has(index) || violatesClaim(row, claim, tolerance),
          ),
        ),
      hypotheses: hypotheses.filter((h) =>
        h.simulations.some((s) => s.runId === id),
      ),
    };
  });
}

/** Names of the varied parameters of `simulations`, sorted. */
export function parametersOf(simulations: readonly Simulation[]): string[] {
  return [
    ...new Set(
      simulations.flatMap((s) =>
        s.samples.flatMap((r) => Object.keys(r.point)),
      ),
    ),
  ].sort();
}

/** Measures for which `simulations` have data. */
export function measuresOf(simulations: readonly Simulation[]): Measure[] {
  const samples = simulations.flatMap((s) => s.samples);
  return [
    "value",
    ...(samples.some((r) => r.roots !== null) ? (["roots"] as const) : []),
    ...(samples.some((r) => r.compare !== null) ? (["compare"] as const) : []),
  ];
}

/** Numbers a sample contributes to `measure`; several for roots, none if not finite. */
export function measured(sample: Sample, measure: Measure): readonly number[] {
  if (measure === "roots") return sample.roots ?? [];
  const value = sample[measure];
  return value === null ? [] : [value];
}

/** JSON with sorted keys, so equal settings give equal text. */
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value !== null && typeof value === "object")
    return `{${Object.entries(value)
      .sort(([a], [b]) => (a < b ? -1 : 1))
      .map(([k, v]) => `${JSON.stringify(k)}:${canonical(v)}`)
      .join(",")}}`;
  return JSON.stringify(value) ?? "null";
}

/**
 * Simulations with the same key ran the same experiment with the same parameters and differ only
 * in seed, precision, tolerance or version. Their plots share their axes.
 */
export function comparisonKey(simulation: Simulation): string {
  const { settings } = simulation;
  return settings === null
    ? simulation.id
    : `${settings.experiment}:${canonical(settings.parameters)}`;
}

export type Extent = readonly [number, number];

/** Smallest interval around `values`, widened if it is a single point; `null` without values. */
export function extent(values: readonly number[]): Extent | null {
  if (values.length === 0) return null;
  const low = Math.min(...values);
  const high = Math.max(...values);
  if (low < high) return [low, high];
  const pad = Math.abs(low) * 0.1 || 1;
  return [low - pad, high + pad];
}
