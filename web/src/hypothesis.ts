// Viewmodel of the hypothesis inspector (UI §7.2; F-17.08).
//
// A hypothesis comes from `hypothesis.created`: wording, epistemic level, the simulation runs
// that motivated it and their findings. `simulation.sample.received` adds the sampled cases of
// those runs. All of this is empirical evidence and stays at its level (CONJECTURED or
// NUMERICALLY_SUPPORTED); nothing here makes it a proof. No event links a hypothesis to a formal
// statement, domains, counterexamples or related theorems yet, so those parts are reported as
// not recorded instead of being guessed from other objects of the run.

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
}

export const OPEN_OBLIGATIONS = [
  "Formalisierung als Lean-Aussage",
  "Formaler Beweis mit Prüfnachweis",
] as const;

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
      obligations: OPEN_OBLIGATIONS,
    });
  }
  return found;
}
