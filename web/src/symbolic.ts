// Viewmodel of the symbolic workspace (UI §11.1; F-21.03).
//
// A calculation comes from `symbolic.calculation.completed` and is symbolic evidence. Only a
// `symbolic.reconstruction.completed` with a checker result makes it formally verified. The
// checked Lean theorem says "expression = result", so it covers the result and not the single
// steps. Only in a calculation with one step is the step itself that theorem.

import type { EventEnvelope } from "./api";

export type Trust = "SYMBOLICALLY_DERIVED" | "FORMALLY_VERIFIED";

export interface Formula {
  readonly text: string;
  /** LaTeX of the engine (F-05.10); `null` if it provides none. */
  readonly latex: string | null;
}

export interface CalculationStep {
  readonly operation: string;
  readonly input: Formula;
  readonly output: Formula;
  readonly trust: Trust;
}

export interface Assumption {
  readonly symbol: string;
  readonly domain: string;
  readonly condition: string | null;
}

/** Outcome of the Lean reconstruction. */
export interface Reconstruction {
  readonly attempts: number;
  /** Tactic and checker result; `null` if no attempt was accepted. */
  readonly proof: { readonly tactic: string; readonly resultId: string } | null;
}

export interface Calculation {
  readonly eventId: string;
  readonly runId: string;
  readonly agentId: string | null;
  readonly timestamp: string;
  readonly expression: Formula;
  readonly result: Formula;
  /** Never empty: a payload without steps counts as one step. */
  readonly steps: readonly CalculationStep[];
  readonly source: string | null;
  readonly sourceVersion: string | null;
  readonly assumptions: readonly Assumption[];
  readonly trust: Trust;
  /** `null` if none was attempted or it has not finished. */
  readonly reconstruction: Reconstruction | null;
}

type Json = Record<string, unknown>;

const str = (value: unknown): string | null =>
  typeof value === "string" && value !== "" ? value : null;

const list = (value: unknown): Json[] =>
  Array.isArray(value)
    ? value.filter((v): v is Json => v !== null && typeof v === "object")
    : [];

const formula = (text: unknown, latex: unknown): Formula => ({
  text: str(text) ?? "",
  latex: str(latex),
});

function reconstructionOf(p: Json): Reconstruction {
  const tactic = str(p.tactic);
  const resultId = str(p.verification_result_id);
  return {
    attempts: typeof p.attempts === "number" ? p.attempts : 0,
    proof:
      p.epistemic_level === "FORMALLY_VERIFIED" &&
      tactic !== null &&
      resultId !== null
        ? { tactic, resultId }
        : null,
  };
}

/** Symbolic calculations of one run in event order. */
export function calculationsOf(
  events: readonly EventEnvelope[],
): Calculation[] {
  const reconstructions = new Map<string, Reconstruction>();
  const uses = new Map<string, number>();
  for (const { type, payload } of events) {
    const id = str(payload.evidence_id);
    if (id === null) continue;
    if (type === "symbolic.calculation.completed")
      uses.set(id, (uses.get(id) ?? 0) + 1);
    if (type === "symbolic.reconstruction.completed") {
      const next = reconstructionOf(payload);
      // A later failed attempt does not undo an accepted proof.
      if (next.proof !== null || !reconstructions.get(id)?.proof)
        reconstructions.set(id, next);
    }
  }
  return events
    .filter((e) => e.type === "symbolic.calculation.completed")
    .map((event) => {
      const p = event.payload;
      const id = str(p.evidence_id);
      // With a reused evidence ID it is unknown which calculation was checked.
      const reconstruction =
        id !== null && uses.get(id) === 1
          ? (reconstructions.get(id) ?? null)
          : null;
      const trust: Trust = reconstruction?.proof
        ? "FORMALLY_VERIFIED"
        : "SYMBOLICALLY_DERIVED";
      const expression = formula(p.expression, p.expression_latex);
      const result = formula(p.result, p.result_latex);
      const recorded = list(p.steps).map((s) => ({
        operation: str(s.operation) ?? "",
        input: formula(s.input, s.input_latex),
        output: formula(s.output, s.output_latex),
      }));
      const steps =
        recorded.length > 0
          ? recorded
          : [
              {
                operation: str(p.operation) ?? "",
                input: expression,
                output: result,
              },
            ];
      return {
        eventId: event.event_id,
        runId: event.run_id,
        agentId: event.agent_id ?? null,
        timestamp: event.timestamp,
        expression,
        result,
        steps: steps.map((s) => ({
          ...s,
          trust: steps.length === 1 ? trust : "SYMBOLICALLY_DERIVED",
        })),
        source: str(p.source),
        sourceVersion: str(p.source_version),
        assumptions: list(p.assumptions).map((a) => ({
          symbol: str(a.symbol) ?? "",
          domain: str(a.domain) ?? "",
          condition: str(a.condition),
        })),
        trust,
        reconstruction,
      };
    });
}
