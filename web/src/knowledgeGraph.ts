// Model of the knowledge graph view (UI §6, F-21.01).
//
// The view adds no status of its own: an edge counts as verified only when the server stored it
// as `VERIFIED` with epistemic level `FORMALLY_VERIFIED`. Every other edge is drawn dashed and
// carries a label naming its level, so a weaker relation never looks like a proven one (UI §6.2).
// Similarity (`SIMILAR_TO`) is never a formal relation and keeps its own dashed style.

import type { Edge, Node } from "@xyflow/react";
import type { KnowledgeEdge, KnowledgeGraphResponse } from "./api";
import { VERIFICATION_STATUS_LABEL } from "./statusLabels";

export const SIMILARITY = "SIMILAR_TO";

export interface EdgeLook {
  verified: boolean;
  label: string;
  dash?: string;
}

export function isVerifiedEdge(edge: KnowledgeEdge): boolean {
  return (
    edge.relation !== SIMILARITY &&
    edge.verification_status === "VERIFIED" &&
    edge.provenance.epistemic_level === "FORMALLY_VERIFIED"
  );
}

/** Line style and label of one edge; colour alone never carries the difference (UI §14.2). */
export function edgeLook(edge: KnowledgeEdge): EdgeLook {
  if (edge.relation === SIMILARITY)
    return {
      verified: false,
      label: `Ähnlichkeit (nicht formal${edge.confidence == null ? "" : `, ${edge.confidence}`})`,
      dash: "2 4",
    };
  if (isVerifiedEdge(edge)) return { verified: true, label: edge.relation };
  return {
    verified: false,
    label: `Hypothese: ${edge.relation} · nicht verifiziert (${edge.provenance.epistemic_level})`,
    dash: "8 4",
  };
}

/** Depth along the edges: an object sits one column right of everything it points to. */
function depths(graph: KnowledgeGraphResponse): Map<string, number> {
  const out = new Map<string, string[]>();
  for (const e of graph.edges) {
    if (e.relation === SIMILARITY) continue;
    out.set(e.from_object_id, [
      ...(out.get(e.from_object_id) ?? []),
      e.to_object_id,
    ]);
  }
  const depth = new Map<string, number>();
  const visit = (id: string, path: Set<string>): number => {
    const known = depth.get(id);
    if (known !== undefined) return known;
    if (path.has(id)) return 0; // cycle: break it instead of looping
    path.add(id);
    const d = Math.max(
      0,
      ...(out.get(id) ?? []).map((target) => visit(target, path) + 1),
    );
    path.delete(id);
    depth.set(id, d);
    return d;
  };
  for (const o of graph.objects) visit(o.object_id, new Set());
  return depth;
}

export function toKnowledgeFlow(
  graph: KnowledgeGraphResponse,
  selectedId: string | null,
  /** Objects to mark, e.g. the dependency chain of the selection (F-21.02). */
  highlighted: ReadonlySet<string> = new Set(),
): { nodes: Node[]; edges: Edge[] } {
  const depth = depths(graph);
  const rows = new Map<number, number>();
  const known = new Set(graph.objects.map((o) => o.object_id));
  const nodes: Node[] = graph.objects.map((o) => {
    const column = depth.get(o.object_id) ?? 0;
    const row = rows.get(column) ?? 0;
    rows.set(column, row + 1);
    const status = VERIFICATION_STATUS_LABEL[o.verification_status];
    const chain = highlighted.has(o.object_id) ? " · in der Kette" : "";
    return {
      id: o.object_id,
      position: { x: column * 260, y: row * 110 },
      data: { label: `${o.object_class}: ${o.name} (${status})${chain}` },
      selected: o.object_id === selectedId,
      className: `knowledge-node knowledge-node-${o.verification_status.toLowerCase()}${highlighted.has(o.object_id) ? " knowledge-node-chain" : ""}`,
      ariaLabel: `${o.object_class} ${o.name}, ${status}${chain}`,
    };
  });
  const edges: Edge[] = graph.edges
    .filter((e) => known.has(e.from_object_id) && known.has(e.to_object_id))
    .map((e) => {
      const look = edgeLook(e);
      return {
        id: e.edge_id,
        source: e.from_object_id,
        target: e.to_object_id,
        label: look.label,
        ariaLabel: `${look.label}: ${e.from_object_id} → ${e.to_object_id}`,
        className: `knowledge-edge${look.verified ? "" : " knowledge-edge-unverified"}`,
        data: { verified: look.verified },
        style: look.dash ? { strokeDasharray: look.dash } : {},
      };
    });
  return { nodes, edges };
}
