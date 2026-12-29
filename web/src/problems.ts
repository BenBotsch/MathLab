// Viewmodel of the Problem Explorer (ARCH §14.1; UI §2.2 Problems; F-21.09).
//
// Problems are registered in the problem stream (`problem.created`, F-03.01). Classification
// (F-03.06), variants (F-03.08) and formalisations are folded from every stream that carries them.
// The formal target statement and its hash come from the `run.created` of the problem's runs,
// which hold the confirmed target (F-14.18). The original input is an artifact and is never
// edited here.

import type { EventEnvelope } from "./api";

/** Run id of the register of imported problems (`mathlab.problems.problem_import.PROBLEM_STREAM_ID`). */
export const PROBLEM_STREAM_ID = "6d617468-6c61-4200-8000-70726f626c6d";

export interface Classification {
  readonly domain: string;
  readonly methods: readonly string[];
  readonly complexity: number;
  readonly classifier: string;
}

export interface Variant {
  readonly variantId: string;
  readonly kind: string;
  readonly description: string | null;
}

/** One formal target statement, as a run confirmed it. */
export interface FormalTarget {
  readonly statementId: string;
  readonly statementHash: string;
  readonly leanCode: string;
}

export interface ProblemRun {
  readonly runId: string;
  readonly title: string;
  readonly mode: string | null;
  readonly statementHash: string;
}

export interface Problem {
  readonly problemId: string;
  readonly title: string;
  readonly inputFormat: string | null;
  /** Artifact of the unchanged original input, or `null` for problems before F-03.01. */
  readonly original: string | null;
  /** Hashes of `problem.formalized`, in order. */
  readonly formalizedHashes: readonly string[];
  /** Informal text given next to a Lean statement; the review compares the two. */
  readonly informalStatement: string | null;
  /** Latest fidelity review of the last formalized statement; `null` before the first. */
  readonly approved: boolean | null;
  /** Domain restrictions and excluded cases of the current canonical form (F-03.17). */
  readonly scope: readonly string[];
  readonly exceptions: readonly string[];
  /** Distinct formal targets of the problem's runs, first seen first. */
  readonly targets: readonly FormalTarget[];
  readonly classification: Classification | null;
  readonly variants: readonly Variant[];
  readonly runs: readonly ProblemRun[];
}

function str(payload: Record<string, unknown>, key: string): string | null {
  const v = payload[key];
  return typeof v === "string" && v.length > 0 ? v : null;
}

function strings(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((v): v is string => typeof v === "string")
    : [];
}

function record(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {};
}

interface Draft {
  problemId: string;
  title: string;
  inputFormat: string | null;
  original: string | null;
  formalizedHashes: string[];
  informalStatement: string | null;
  approved: boolean | null;
  scope: string[];
  exceptions: string[];
  targets: FormalTarget[];
  classification: Classification | null;
  variants: Variant[];
  runs: ProblemRun[];
}

/**
 * All problems of the problem stream and of the runs' events. A problem only known from a run
 * (e.g. a golden task) is listed under the run's title. A later classification replaces an earlier
 * one; variants and runs keep their first record.
 */
export function foldProblems(
  problemEvents: readonly EventEnvelope[],
  runs: readonly { runId: string; events: readonly EventEnvelope[] }[],
): Problem[] {
  const problems = new Map<string, Draft>();
  const get = (id: string, title: string): Draft => {
    let p = problems.get(id);
    if (!p) {
      p = {
        problemId: id,
        title,
        inputFormat: null,
        original: null,
        formalizedHashes: [],
        informalStatement: null,
        approved: null,
        scope: [],
        exceptions: [],
        targets: [],
        classification: null,
        variants: [],
        runs: [],
      };
      problems.set(id, p);
    }
    return p;
  };
  const streams = [
    { runId: null as string | null, events: problemEvents },
    ...runs,
  ];
  // problem.created first, so a problem keeps its registered title.
  for (const { events } of streams)
    for (const { type, payload } of events) {
      if (type !== "problem.created") continue;
      const id = str(payload, "problem_id");
      const title = str(payload, "title");
      if (id === null || title === null || problems.has(id)) continue;
      const p = get(id, title);
      p.inputFormat = str(payload, "input_format");
      p.original = str(payload, "original");
      p.informalStatement = str(payload, "informal_statement");
    }
  // Reviews name the formal statement, not the problem.
  const statements = new Map<string, Draft>();
  for (const { runId, events } of streams)
    for (const { type, payload } of events) {
      if (type === "statement.fidelity.reviewed") {
        const statement = str(payload, "formal_statement_id");
        const p = statements.get(statement ?? "");
        if (p && typeof payload.approved === "boolean")
          p.approved = payload.approved;
        continue;
      }
      const id = str(payload, "problem_id");
      if (id === null) continue;
      if (type === "run.created" && runId !== null) {
        const title = str(payload, "title") ?? runId;
        const hash = str(payload, "statement_hash");
        const statementId = str(payload, "statement_id");
        const lean = str(payload, "lean_code");
        if (hash === null || statementId === null || lean === null) continue;
        const p = get(id, title);
        if (!p.runs.some((r) => r.runId === runId))
          p.runs.push({
            runId,
            title,
            mode: str(payload, "mode"),
            statementHash: hash,
          });
        if (!p.targets.some((t) => t.statementHash === hash))
          p.targets.push({ statementId, statementHash: hash, leanCode: lean });
      } else if (type === "problem.formalized") {
        const hash = str(payload, "statement_hash");
        const p = problems.get(id);
        if (p && hash !== null && !p.formalizedHashes.includes(hash))
          p.formalizedHashes.push(hash);
        const statement = str(payload, "formal_statement_id");
        if (p && statement !== null && !statements.has(statement)) {
          statements.set(statement, p);
          p.approved = null;
        }
      } else if (type === "problem.canonicalized") {
        // The server continues the form of the register, not the one of an ingestion run.
        const p = problems.get(id);
        if (!p || runId !== null) continue;
        const content = record(record(payload.form).content);
        p.scope = strings(content.scope);
        p.exceptions = strings(content.exceptions);
      } else if (type === "problem.classified") {
        const p = problems.get(id);
        const domain = str(payload, "domain");
        const methods = payload.methods;
        const complexity = payload.complexity;
        if (!p || domain === null || !Array.isArray(methods)) continue;
        if (typeof complexity !== "number") continue;
        p.classification = {
          domain,
          methods: methods.filter((m): m is string => typeof m === "string"),
          complexity,
          classifier: str(payload, "classifier") ?? "unbekannt",
        };
      } else if (type === "problem.variant.created") {
        const p = problems.get(id);
        const variantId = str(payload, "variant_id");
        const kind = str(payload, "kind");
        if (!p || variantId === null || kind === null) continue;
        if (p.variants.some((v) => v.variantId === variantId)) continue;
        const variant = payload.variant;
        const description =
          typeof variant === "object" && variant !== null
            ? str(variant as Record<string, unknown>, "description")
            : null;
        p.variants.push({ variantId, kind, description });
      }
    }
  return [...problems.values()].sort((a, b) => a.title.localeCompare(b.title));
}
