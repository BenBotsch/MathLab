// Lemma provenance of a proof node in the inspector (UI §7.1 points 5 and 10; F-17.05).
//
// Shown are the library theorems the node's step cites (`library_references` of
// `proof.step.proposed`, with library and version), the further sources of that step, and the
// discovered lemmas linked to the node by `proof.relation.added`. Every entry carries the event
// sequence it comes from, so the inspector can jump to it in the timeline. An entry whose events
// name no origin is marked "without source"; nothing is filled in. A discovered lemma lists every
// verification result its `lemma.verified` events name, oldest first, so a recheck (F-20.15)
// shows the earlier and the new result side by side.

import type { EventEnvelope } from "./api";
import { stepOf } from "./verification";

export type LemmaStatus = "VERIFIED" | "UNVERIFIED";

export interface LemmaVerificationResult {
  readonly resultId: string;
  readonly sequence: number;
}

export interface LemmaEntry {
  readonly name: string;
  readonly kind: "LIBRARY" | "LEMMA" | "SOURCE";
  /** Origin as text, e.g. `Mathlib@v4.9.0` or `AGENT agent-1`; `null` means without source. */
  readonly source: string | null;
  readonly status: LemmaStatus;
  /** Sequence of the event the entry is read from, for the timeline jump. */
  readonly sequence: number;
  /** ID of a discovered lemma (`LEMMA` only), the target of `lemma.recheck`. */
  readonly lemmaId?: string;
  /** Verification results of a discovered lemma, oldest first; empty for other kinds. */
  readonly results: readonly LemmaVerificationResult[];
}

function text(payload: Record<string, unknown>, key: string): string | null {
  const value = payload[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

function objects(payload: Record<string, unknown>, key: string) {
  const value = payload[key];
  return Array.isArray(value)
    ? value.filter(
        (v): v is Record<string, unknown> =>
          typeof v === "object" && v !== null && !Array.isArray(v),
      )
    : [];
}

/** Lemmas and sources of `nodeId` after `events`, in event order. */
export function nodeLemmas(
  events: readonly EventEnvelope[],
  nodeId: string,
): LemmaEntry[] {
  const stepId = stepOf(events, nodeId);
  const stepVerified = events.some(
    ({ type, payload }) =>
      type === "proof.step.verified" &&
      stepId !== null &&
      text(payload, "step_id") === stepId &&
      text(payload, "verification_result_id") !== null,
  );
  const lemmas = new Map<string, { name: string; sequence: number }>();
  const verified = new Map<string, LemmaVerificationResult[]>();
  const linked: string[] = [];
  const entries: LemmaEntry[] = [];
  let proposed = false;
  for (const { type, payload, sequence } of events) {
    if (type === "lemma.discovered") {
      const id = text(payload, "lemma_id");
      const name = text(payload, "name");
      if (id !== null && name !== null && !lemmas.has(id))
        lemmas.set(id, { name, sequence });
    } else if (type === "lemma.verified") {
      const id = text(payload, "lemma_id");
      const resultId = text(payload, "verification_result_id");
      if (id !== null && resultId !== null)
        verified.set(id, [...(verified.get(id) ?? []), { resultId, sequence }]);
    } else if (type === "proof.relation.added") {
      const relation = text(payload, "relation");
      if (relation !== "DEPENDS_ON" && relation !== "REUSES") continue;
      const from = text(payload, "source_id");
      const to = text(payload, "target_node_id");
      const other = from === nodeId ? to : to === nodeId ? from : null;
      if (other !== null && !linked.includes(other)) linked.push(other);
    } else if (
      type === "proof.step.proposed" &&
      !proposed &&
      stepId !== null &&
      text(payload, "step_id") === stepId
    ) {
      proposed = true;
      const status: LemmaStatus = stepVerified ? "VERIFIED" : "UNVERIFIED";
      for (const ref of objects(payload, "library_references")) {
        const name = text(ref, "name");
        if (name === null) continue;
        const library = text(ref, "library");
        const version = text(ref, "library_version");
        entries.push({
          name,
          kind: "LIBRARY",
          source:
            library === null || version === null
              ? null
              : `${library}@${version}`,
          status,
          sequence,
          results: [],
        });
      }
      for (const ref of objects(payload, "sources")) {
        const identifier = text(ref, "identifier");
        if (identifier === null) continue;
        const kind = text(ref, "kind");
        entries.push({
          name: identifier,
          kind: "SOURCE",
          source: kind,
          status,
          sequence,
          results: [],
        });
      }
    }
  }
  for (const id of linked) {
    const lemma = lemmas.get(id);
    if (!lemma) continue;
    const results = verified.get(id) ?? [];
    entries.push({
      name: lemma.name,
      kind: "LEMMA",
      source: null,
      status: results.length > 0 ? "VERIFIED" : "UNVERIFIED",
      sequence: lemma.sequence,
      lemmaId: id,
      results,
    });
  }
  return entries;
}
