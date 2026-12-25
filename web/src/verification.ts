// Verification of a proof step in the inspector (UI §7.1 point 6; F-17.03, F-17.04).
//
// A step counts as verified only through `proof.step.verified` with a `verification_result_id`
// and an archive manifest (`artifact`, F-04.08). Without the manifest the inspector shows the
// status "open" and no check mark, whatever else the events say. The manifest names the Lean
// source, the log and the axiom report (`mathlab.engines.verification_archive`); they are loaded
// only when the user asks for them, because logs can be large.

import type { EventEnvelope } from "./api";

export type StepVerification =
  | {
      readonly status: "VERIFIED";
      readonly stepId: string;
      readonly resultId: string;
      readonly manifest: string;
    }
  | {
      readonly status: "REJECTED";
      readonly stepId: string;
      readonly failureCode: string | null;
      readonly message: string | null;
    }
  | { readonly status: "OPEN"; readonly stepId: string | null };

function text(payload: Record<string, unknown>, key: string): string | null {
  const value = payload[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** The step id of the expansion that `nodeId` is or hangs below, if any. */
export function stepOf(
  events: readonly EventEnvelope[],
  nodeId: string,
): string | null {
  const steps = new Map<string, string | null>();
  const parents = new Map<string, string | null>();
  for (const { type, payload } of events) {
    if (type === "proof.expansion.created") {
      const id = text(payload, "expansion_id");
      if (id !== null && !steps.has(id))
        steps.set(id, text(payload, "step_id"));
    } else if (type === "proof.goal.created") {
      const id = text(payload, "proof_node_id");
      if (id !== null && !parents.has(id))
        parents.set(id, text(payload, "parent_node_id"));
    }
  }
  if (steps.has(nodeId)) return steps.get(nodeId) ?? null;
  const parent = parents.get(nodeId);
  return parent == null ? null : (steps.get(parent) ?? null);
}

/**
 * The steps a prover proposed directly at the node. On a subgoal, a step that also has an
 * expansion is left out: in runs written before F-08.19 the search checked such a proof
 * against the run's whole target, not against the subgoal.
 */
function proposedAt(
  events: readonly EventEnvelope[],
  nodeId: string,
): Set<string> {
  const steps = new Set<string>();
  const searched = new Set<string>();
  let subgoal = false;
  for (const { type, payload, proof_node_id } of events) {
    const step = text(payload, "step_id");
    if (type === "proof.step.proposed" && proof_node_id === nodeId && step)
      steps.add(step);
    else if (type === "proof.expansion.created" && step) searched.add(step);
    else if (
      type === "proof.goal.created" &&
      text(payload, "proof_node_id") === nodeId &&
      text(payload, "parent_node_id") !== null
    )
      subgoal = true;
  }
  if (subgoal) for (const step of searched) steps.delete(step);
  return steps;
}

/**
 * The id a check event proves the node with, or `null`: a step proposed at the node, or the node
 * itself where a prover checked it as a lemma.
 */
function provedBy(
  { type, payload }: EventEnvelope,
  nodeId: string,
  direct: ReadonlySet<string>,
): string | null {
  if (type === "lemma.verified")
    return text(payload, "lemma_id") === nodeId ? nodeId : null;
  if (type !== "proof.step.verified") return null;
  const step = text(payload, "step_id");
  return step !== null && direct.has(step) ? step : null;
}

/**
 * Check results of the verified proof steps of `nodeId`: the step of its expansion and the steps
 * a prover proposed directly at the node.
 */
export function verifiedResults(
  events: readonly EventEnvelope[],
  nodeId: string,
): string[] {
  const direct = proposedAt(events, nodeId);
  const expanded = stepOf(events, nodeId);
  const results = new Set<string>();
  for (const event of events) {
    const { type, payload } = event;
    const proves =
      provedBy(event, nodeId, direct) !== null ||
      (type === "proof.step.verified" &&
        expanded !== null &&
        text(payload, "step_id") === expanded);
    const result = text(payload, "verification_result_id");
    if (proves && result !== null) results.add(result);
  }
  return [...results];
}

/** A verified check needs a result and an archive manifest. */
function verifiedCheck(
  { payload }: EventEnvelope,
  stepId: string,
): StepVerification | null {
  const resultId = text(payload, "verification_result_id");
  const manifest = text(payload, "artifact");
  if (resultId === null || manifest === null) return null;
  return { status: "VERIFIED", stepId, resultId, manifest };
}

/**
 * Verification status of `nodeId` after `events`. A proof checked directly at the node wins: it
 * proves the node, while other rejected candidates there say nothing about it (F-17.15).
 * Otherwise the step of the node's expansion counts, and its first check result wins.
 */
export function stepVerification(
  events: readonly EventEnvelope[],
  nodeId: string,
): StepVerification {
  const direct = proposedAt(events, nodeId);
  for (const event of events) {
    const step = provedBy(event, nodeId, direct);
    if (step === null) continue;
    const verified = verifiedCheck(event, step);
    if (verified !== null) return verified;
  }
  const stepId = stepOf(events, nodeId);
  if (stepId === null) return { status: "OPEN", stepId };
  for (const event of events) {
    const { type, payload } = event;
    if (text(payload, "step_id") !== stepId) continue;
    if (type === "proof.step.verified") {
      const verified = verifiedCheck(event, stepId);
      if (verified !== null) return verified;
    }
    if (type === "proof.step.rejected")
      return {
        status: "REJECTED",
        stepId,
        failureCode: text(payload, "failure_code"),
        message: text(payload, "message"),
      };
  }
  return { status: "OPEN", stepId };
}

/** The fields of `VerificationManifest` the inspector reads. */
export interface Manifest {
  readonly source: string;
  readonly log: string;
  readonly axiomReport: string | null;
  readonly recheck: string | null;
  readonly checker: string | null;
  readonly checkerVersion: string | null;
  readonly toolchain: string | null;
}

function record(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value))
    throw new Error("expected a JSON object");
  return value as Record<string, unknown>;
}

/** Parse a stored manifest. Throws if source or log is missing. */
export function parseManifest(json: string): Manifest {
  const data = record(JSON.parse(json));
  const source = text(data, "source");
  const log = text(data, "log");
  if (source === null || log === null)
    throw new Error("manifest names no source or log");
  return {
    source,
    log,
    axiomReport: text(data, "axiom_report"),
    recheck: text(data, "recheck"),
    checker: text(data, "checker"),
    checkerVersion: text(data, "checker_version"),
    toolchain: text(data, "toolchain"),
  };
}

export interface CheckLog {
  readonly exitCode: number | null;
  readonly timedOut: boolean;
  readonly output: string;
}

/** Parse the stored sandbox log: exit code, timeout flag, stdout and stderr. */
export function parseLog(json: string): CheckLog {
  const data = record(JSON.parse(json));
  const exit = data["exit_code"];
  const parts = [data["stdout"], data["stderr"]].filter(
    (part): part is string => typeof part === "string" && part.length > 0,
  );
  return {
    exitCode: typeof exit === "number" ? exit : null,
    timedOut: data["timed_out"] === true,
    output: parts.join("\n"),
  };
}

export interface AxiomReport {
  readonly theorem: string | null;
  readonly axioms: readonly string[];
  readonly rejected: readonly string[];
  readonly sorry: readonly string[];
  readonly extraTrust: readonly string[];
  readonly custom: readonly string[];
}

function names(data: Record<string, unknown>, key: string): string[] {
  const value = data[key];
  return Array.isArray(value)
    ? value.filter((v): v is string => typeof v === "string")
    : [];
}

/** Parse the stored axiom report (`AxiomReport` of `mathlab.engines.lean_check`). */
export function parseAxiomReport(json: string): AxiomReport {
  const data = record(JSON.parse(json));
  return {
    theorem: text(data, "theorem"),
    axioms: names(data, "axioms"),
    rejected: names(data, "rejected"),
    sorry: names(data, "sorry"),
    extraTrust: names(data, "extra_trust"),
    custom: names(data, "custom"),
  };
}

export interface LeanMessage {
  readonly line: number;
  readonly column: number;
  readonly severity: "error" | "warning" | "info";
  readonly message: string;
}

const MESSAGE = /^[^\n:]*\.lean:(\d+):(\d+): (error|warning|info): (.*)$/;

/**
 * Lean diagnostics of the form `file.lean:LINE:COL: severity: message`, so each one can be
 * linked to its code line. Continuation lines belong to the message above them.
 */
export function leanMessages(output: string): LeanMessage[] {
  const found: LeanMessage[] = [];
  for (const line of output.split("\n")) {
    const match = MESSAGE.exec(line.trimEnd());
    if (match) {
      found.push({
        line: Number(match[1]),
        column: Number(match[2]),
        severity: match[3] as LeanMessage["severity"],
        message: match[4]!,
      });
    } else if (found.length > 0 && line.trim().length > 0) {
      const last = found[found.length - 1]!;
      found[found.length - 1] = {
        ...last,
        message: `${last.message}\n${line.trimEnd()}`,
      };
    }
  }
  return found;
}

export type TokenKind = "keyword" | "comment" | "string" | "number" | "text";

export interface Token {
  readonly kind: TokenKind;
  readonly text: string;
}

const KEYWORDS = new Set([
  "theorem",
  "lemma",
  "def",
  "example",
  "axiom",
  "instance",
  "structure",
  "inductive",
  "where",
  "by",
  "have",
  "show",
  "fun",
  "let",
  "in",
  "match",
  "with",
  "if",
  "then",
  "else",
  "do",
  "import",
  "open",
  "namespace",
  "section",
  "end",
  "variable",
  "calc",
  "sorry",
  "induction",
  "cases",
  "rcases",
  "intro",
  "exact",
  "apply",
  "simp",
  "rw",
  "omega",
  "linarith",
  "ring",
  "decide",
  "native_decide",
]);

const TOKEN =
  /(--[^\n]*)|("(?:[^"\\]|\\.)*")|(\b\d+\b)|([A-Za-z_][A-Za-z0-9_'.]*)|([\s\S])/g;

/**
 * Syntax highlighting of one Lean line for the read-only code view: keywords and tactics,
 * line comments, strings and numbers. Everything else stays plain text; nothing is interpreted.
 */
export function highlightLean(line: string): Token[] {
  const tokens: Token[] = [];
  const push = (kind: TokenKind, value: string) => {
    const last = tokens[tokens.length - 1];
    if (last && last.kind === kind && kind === "text")
      tokens[tokens.length - 1] = { kind, text: last.text + value };
    else tokens.push({ kind, text: value });
  };
  for (const match of line.matchAll(TOKEN)) {
    if (match[1]) push("comment", match[1]);
    else if (match[2]) push("string", match[2]);
    else if (match[3]) push("number", match[3]);
    else if (match[4])
      push(KEYWORDS.has(match[4]) ? "keyword" : "text", match[4]);
    else push("text", match[5]!);
  }
  return tokens;
}

/**
 * The proof graph node at which the check `resultId` proved something (F-13.10): the lemma's
 * node, the node a prover proposed the step at, or else the expansion of the step. `null` if none
 * of these is in the graph.
 */
export function nodeOfResult(
  events: readonly EventEnvelope[],
  resultId: string,
): string | null {
  const nodes = new Set<string>();
  let step: string | null = null;
  let lemma: string | null = null;
  for (const { type, payload } of events) {
    if (type === "proof.goal.created") {
      const id = text(payload, "proof_node_id");
      if (id !== null) nodes.add(id);
    } else if (type === "proof.expansion.created") {
      const id = text(payload, "expansion_id");
      if (id !== null) nodes.add(id);
    } else if (text(payload, "verification_result_id") === resultId) {
      if (type === "proof.step.verified") step ??= text(payload, "step_id");
      else if (type === "lemma.verified") lemma ??= text(payload, "lemma_id");
    }
  }
  if (lemma !== null && nodes.has(lemma)) return lemma;
  if (step === null) return null;
  const about = events.filter((e) => text(e.payload, "step_id") === step);
  const proposed = about.find(
    (e) =>
      e.type === "proof.step.proposed" &&
      e.proof_node_id != null &&
      nodes.has(e.proof_node_id) &&
      verifiedResults(events, e.proof_node_id).includes(resultId),
  )?.proof_node_id;
  if (proposed != null) return proposed;
  const expansion = about.find((e) => e.type === "proof.expansion.created");
  return expansion ? text(expansion.payload, "expansion_id") : null;
}

/** The first root goal of the graph: it states the target of the run; `null` without a graph. */
export function rootGoal(events: readonly EventEnvelope[]): string | null {
  const root = events.find(
    (e) =>
      e.type === "proof.goal.created" &&
      text(e.payload, "parent_node_id") === null,
  );
  return root ? text(root.payload, "proof_node_id") : null;
}
