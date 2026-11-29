// Viewmodel of the proof search graph (UI §4.1; F-16.01).
//
// The AND-OR hypergraph of F-08.02 (`mathlab.proof_graph`) is rebuilt from the run's events and
// mapped onto React Flow nodes and edges. A goal is an OR node: its expansions are alternative
// strategies (`OR` edges). An expansion is an AND node: all its subgoals must be proven (`AND`
// edges). `proof.relation.added` adds the cross edges `DEPENDS_ON`, `REUSES` and `REFUTES`.
//
// The viewmodel carries structure only. Node status stays with the server (F-15.09, F-16.02);
// nothing here derives `VERIFIED`. Events that refer to unknown nodes are ignored, as in the
// server projection; the counterexample of a `REFUTES` edge gets its own node.

import type { Edge, Node } from "@xyflow/react";
import { MarkerType } from "@xyflow/react";
import type { EventEnvelope } from "./api";

export const EDGE_KINDS = [
  "OR",
  "AND",
  "DEPENDS_ON",
  "REUSES",
  "REFUTES",
] as const;
export type EdgeKind = (typeof EDGE_KINDS)[number];
export type GraphNodeKind = "GOAL" | "EXPANSION" | "COUNTEREXAMPLE";

export interface GraphNode {
  readonly id: string;
  readonly kind: GraphNodeKind;
  readonly label: string;
  /** Expansion or goal this node hangs below; `null` for the root goal and counterexamples. */
  readonly parent: string | null;
}

export interface GraphEdge {
  readonly id: string;
  readonly kind: EdgeKind;
  readonly source: string;
  readonly target: string;
}

export interface ProofGraphModel {
  readonly nodes: readonly GraphNode[];
  readonly edges: readonly GraphEdge[];
}

/**
 * How each edge kind looks. Every kind differs in line pattern and label, not only in colour
 * (UI §4.3, §14.2); colours are design tokens.
 */
export const EDGE_STYLE: Record<
  EdgeKind,
  {
    label: string;
    description: string;
    color: string;
    width: number;
    dash?: string;
  }
> = {
  OR: {
    label: "ODER",
    description: "Alternative Strategie, eine genügt",
    color: "var(--color-text-muted)",
    width: 1.5,
  },
  AND: {
    label: "UND",
    description: "Teilziel, alle sind nachzuweisen",
    color: "var(--color-text)",
    width: 3,
  },
  DEPENDS_ON: {
    label: "beruht auf",
    description: "Schritt beruht auf einem Lemma",
    color: "var(--color-primary)",
    width: 2,
    dash: "8 4",
  },
  REUSES: {
    label: "nutzt erneut",
    description: "Verifiziertes Lemma in anderem Zweig",
    color: "var(--color-discovery)",
    width: 2,
    dash: "2 4",
  },
  REFUTES: {
    label: "widerlegt",
    description: "Gegenbeispiel widerlegt die Aussage",
    color: "var(--color-danger)",
    width: 2,
    dash: "10 3 2 3",
  },
};

const RELATIONS = new Set<string>(["DEPENDS_ON", "REUSES", "REFUTES"]);

function text(payload: Record<string, unknown>, key: string): string | null {
  const value = payload[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** Rebuild the hypergraph from events in sequence order. */
export function buildProofGraph(
  events: readonly EventEnvelope[],
): ProofGraphModel {
  const nodes = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];
  const add = (kind: EdgeKind, source: string, target: string) =>
    edges.push({ id: `${kind}:${source}->${target}`, kind, source, target });

  for (const { type, payload } of events) {
    if (type === "proof.goal.created") {
      const id = text(payload, "proof_node_id");
      const goal = text(payload, "goal");
      const parent = text(payload, "parent_node_id");
      if (id === null || goal === null || nodes.has(id)) continue;
      if (parent !== null && nodes.get(parent)?.kind !== "EXPANSION") continue;
      nodes.set(id, { id, kind: "GOAL", label: goal, parent });
      if (parent !== null) add("AND", parent, id);
    } else if (type === "proof.expansion.created") {
      const id = text(payload, "expansion_id");
      const goal = text(payload, "goal_node_id");
      const action = text(payload, "action");
      if (id === null || goal === null || action === null || nodes.has(id))
        continue;
      if (nodes.get(goal)?.kind !== "GOAL") continue;
      nodes.set(id, { id, kind: "EXPANSION", label: action, parent: goal });
      add("OR", goal, id);
    } else if (type === "proof.relation.added") {
      const relation = text(payload, "relation");
      const source = text(payload, "source_id");
      const target = text(payload, "target_node_id");
      if (
        relation === null ||
        !RELATIONS.has(relation) ||
        source === null ||
        target === null
      )
        continue;
      if (!nodes.has(target)) continue;
      if (relation === "REFUTES") {
        if (!nodes.has(source))
          nodes.set(source, {
            id: source,
            kind: "COUNTEREXAMPLE",
            label: "Gegenbeispiel",
            parent: null,
          });
      } else if (!nodes.has(source)) continue;
      add(relation as EdgeKind, source, target);
    }
  }
  return { nodes: [...nodes.values()], edges };
}

const COLUMN = 240;
const ROW = 110;

/**
 * Place nodes in layers below their parent. A placeholder layout until F-16.03 brings real
 * layouts; it keeps siblings apart and is deterministic.
 */
function positions(
  model: ProofGraphModel,
): Map<string, { x: number; y: number }> {
  const children = new Map<string | null, GraphNode[]>();
  for (const node of model.nodes) {
    const list = children.get(node.parent) ?? [];
    list.push(node);
    children.set(node.parent, list);
  }
  const placed = new Map<string, { x: number; y: number }>();
  let column = 0;
  const visit = (node: GraphNode, depth: number): number => {
    const kids = children.get(node.id) ?? [];
    let x: number;
    if (kids.length === 0) {
      x = column++ * COLUMN;
    } else {
      const xs = kids.map((kid) => visit(kid, depth + 1));
      x = (xs[0]! + xs[xs.length - 1]!) / 2;
    }
    placed.set(node.id, { x, y: depth * ROW });
    return x;
  };
  for (const root of children.get(null) ?? []) visit(root, 0);
  return placed;
}

export interface FlowNodeData extends Record<string, unknown> {
  label: string;
  kind: GraphNodeKind;
}

/** React Flow nodes and edges of the model; every edge carries its label and line pattern. */
export function toFlow(model: ProofGraphModel): {
  nodes: Node<FlowNodeData>[];
  edges: Edge[];
} {
  const placed = positions(model);
  const nodes = model.nodes.map((node) => ({
    id: node.id,
    position: placed.get(node.id) ?? { x: 0, y: 0 },
    data: { label: node.label, kind: node.kind },
    className: `proof-node proof-node-${node.kind.toLowerCase()}`,
  }));
  const edges = model.edges.map((edge): Edge => {
    const style = EDGE_STYLE[edge.kind];
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      label: style.label,
      ariaLabel: `${style.label}: ${edge.source} → ${edge.target}`,
      className: `proof-edge proof-edge-${edge.kind.toLowerCase()}`,
      data: { kind: edge.kind },
      style: {
        stroke: style.color,
        strokeWidth: style.width,
        ...(style.dash ? { strokeDasharray: style.dash } : {}),
      },
      labelStyle: { fill: style.color },
      markerEnd: { type: MarkerType.ArrowClosed, color: style.color },
    };
  });
  return { nodes, edges };
}
