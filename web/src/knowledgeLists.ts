import type { KnowledgeGraphResponse, KnowledgeObject } from "./api";
import { TRUST_LEVEL_LABEL, VERIFICATION_STATUS_LABEL } from "./statusLabels";

/**
 * Rows of the lists "Theorems & Lemmas" and "Methods" (F-21.11), taken from the knowledge graph.
 * Verification status and trust level are shown as the server sets them; nothing is derived here.
 */
export type ListKind = "theorems" | "methods";

const CLASSES: Readonly<Record<ListKind, readonly string[]>> = {
  theorems: ["Theorem", "Lemma"],
  methods: ["ProofMethod"],
};

export function listObjects(
  graph: KnowledgeGraphResponse,
  kind: ListKind,
): KnowledgeObject[] {
  return graph.objects
    .filter((o) => CLASSES[kind].includes(o.object_class))
    .sort((a, b) => a.name.localeCompare(b.name));
}

/** Case-insensitive match of every word of the query against name, class, status and source. */
export function searchObjects(
  objects: readonly KnowledgeObject[],
  query: string,
): KnowledgeObject[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return objects.filter((o) => {
    const text =
      `${o.name} ${o.object_class} ${VERIFICATION_STATUS_LABEL[o.verification_status]} ${TRUST_LEVEL_LABEL[o.trust_level]} ${o.verification_status} ${o.trust_level} ${o.source_id}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });
}
