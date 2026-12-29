// Viewmodel of the proof search graph (UI §4.1; F-16.01).
//
// The AND-OR hypergraph of F-08.02 (`mathlab.proofs.proof_graph`) is rebuilt from the run's events and
// mapped onto React Flow nodes and edges. A goal is an OR node: its expansions are alternative
// strategies (`OR` edges). An expansion is an AND node: all its subgoals must be proven (`AND`
// edges). `proof.relation.added` adds the cross edges `DEPENDS_ON`, `REUSES` and `REFUTES`.
//
// Structure comes from the events. Node status comes from `GET /runs/{id}/proof-graph` (F-16.02);
// nothing here derives `VERIFIED`, and a `VERIFIED` without a verified step that carries a
// `verification_result_id` is not shown as verified (UI §20, criterion 7). Events that refer to unknown nodes are ignored, as in the
// server projection; the counterexample of a `REFUTES` edge gets its own node.

import { REVOKED_TYPE } from "./revocation";
import type { Edge, Node } from "@xyflow/react";
import type { EventEnvelope, ProofGraphResponse, ProofNodeStatus } from "./api";

// `MarkerType.ArrowClosed`. Importing the enum would load the graph library with this viewmodel,
// which the timeline and the replay use without a graph (F-26.23).
const ARROW = "arrowclosed";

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
  /** Action kind of the expansion, or of the expansion a goal hangs below. */
  readonly method: string | null;
  /** `agent_id` of the event that created the node. */
  readonly agent: string | null;
  /** Timestamp of the last event that touched the node. */
  readonly updatedAt: string;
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
  /** Latest priority and solvability estimate per node, from events (F-16.10). */
  readonly assessments?: ReadonlyMap<string, NodeAssessment>;
}

export type PriorityLevel = "LOW" | "NORMAL" | "HIGH";

/** Priority of a search branch from `branch.prioritized` (F-20.03), with its reason. */
export interface NodePriority {
  readonly level: PriorityLevel;
  readonly reason: string | null;
}

/**
 * Estimated solvability from `proof.node.assessed`: an estimate in 0..1 with who made it,
 * never evidence and never a status.
 */
export interface NodeEstimate {
  readonly value: number;
  readonly estimator: string;
  readonly basis: "MODEL_ESTIMATE" | "HEURISTIC";
}

export interface NodeAssessment {
  readonly priority: NodePriority | null;
  readonly estimate: NodeEstimate | null;
}

const PRIORITY_LEVELS = new Set<string>(["LOW", "NORMAL", "HIGH"]);
const BASES = new Set<string>(["MODEL_ESTIMATE", "HEURISTIC"]);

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
  const assessments = new Map<string, NodeAssessment>();
  const assess = (id: string, change: Partial<NodeAssessment>) =>
    assessments.set(id, {
      priority: null,
      estimate: null,
      ...assessments.get(id),
      ...change,
    });
  const add = (kind: EdgeKind, source: string, target: string) =>
    edges.push({ id: `${kind}:${source}->${target}`, kind, source, target });

  const touch = (id: string, timestamp: string) => {
    const node = nodes.get(id);
    if (node && timestamp > node.updatedAt)
      nodes.set(id, { ...node, updatedAt: timestamp });
  };

  for (const { type, payload, timestamp, agent_id, proof_node_id } of events) {
    const agent = agent_id ?? null;
    if (proof_node_id) touch(proof_node_id, timestamp);
    if (type === "proof.goal.created") {
      const id = text(payload, "proof_node_id");
      const goal = text(payload, "goal");
      const parent = text(payload, "parent_node_id");
      if (id === null || goal === null || nodes.has(id)) continue;
      if (parent !== null && nodes.get(parent)?.kind !== "EXPANSION") continue;
      nodes.set(id, {
        id,
        kind: "GOAL",
        label: goal,
        parent,
        method: parent === null ? null : (nodes.get(parent)?.method ?? null),
        agent,
        updatedAt: timestamp,
      });
      if (parent !== null) add("AND", parent, id);
    } else if (type === "proof.expansion.created") {
      const id = text(payload, "expansion_id");
      const goal = text(payload, "goal_node_id");
      const action = text(payload, "action");
      if (id === null || goal === null || action === null || nodes.has(id))
        continue;
      if (nodes.get(goal)?.kind !== "GOAL") continue;
      nodes.set(id, {
        id,
        kind: "EXPANSION",
        label: action,
        parent: goal,
        method: text(payload, "action_kind"),
        agent,
        updatedAt: timestamp,
      });
      touch(goal, timestamp);
      add("OR", goal, id);
    } else if (type === "branch.prioritized") {
      const id = text(payload, "branch_id");
      const level = text(payload, "new_priority");
      if (id === null || !nodes.has(id) || level === null) continue;
      if (!PRIORITY_LEVELS.has(level)) continue;
      assess(id, {
        priority: {
          level: level as PriorityLevel,
          reason: text(payload, "reason"),
        },
      });
    } else if (type === "proof.node.assessed") {
      const id = text(payload, "proof_node_id");
      const value = payload.estimated_solvability;
      const estimator = text(payload, "estimator");
      const basis = text(payload, "basis");
      if (id === null || !nodes.has(id) || estimator === null) continue;
      if (typeof value !== "number" || !(value >= 0 && value <= 1)) continue;
      if (basis === null || !BASES.has(basis)) continue;
      assess(id, {
        estimate: {
          value,
          estimator,
          basis: basis as NodeEstimate["basis"],
        },
      });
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
            method: null,
            agent,
            updatedAt: timestamp,
          });
      } else if (!nodes.has(source)) continue;
      add(relation as EdgeKind, source, target);
      touch(target, timestamp);
    }
  }
  return { nodes: [...nodes.values()], edges, assessments };
}

export const COLUMN = 260;
export const ROW = 190;

/** Children of each node in the tree of `parent` links; roots are under `null`. */
function childrenOf(
  nodes: readonly GraphNode[],
): Map<string | null, GraphNode[]> {
  const children = new Map<string | null, GraphNode[]>();
  for (const node of nodes) {
    const list = children.get(node.parent) ?? [];
    list.push(node);
    children.set(node.parent, list);
  }
  return children;
}

/**
 * Hierarchical layout (UI §4.4, F-16.03): each node sits one row below its parent, every leaf gets
 * its own column and a parent is centred over its children, so subtrees never overlap. Only the
 * given nodes are placed, so a collapsed subtree frees its space. Deterministic in event order.
 */
export function hierarchicalLayout(
  nodes: readonly GraphNode[],
): Map<string, { x: number; y: number }> {
  const ids = new Set(nodes.map((n) => n.id));
  const children = childrenOf(nodes);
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
  for (const node of nodes)
    if (node.parent === null || !ids.has(node.parent)) visit(node, 0);
  return placed;
}

export const LAYOUTS = [
  { id: "hierarchical", label: "Hierarchisch" },
  { id: "method", label: "Nach Methode" },
  { id: "time", label: "Nach Zeit" },
  { id: "dependency", label: "Nach Abhängigkeit" },
] as const;
export type LayoutKind = (typeof LAYOUTS)[number]["id"];

/** Label of the method column for nodes without a method. */
export const NO_METHOD = "ohne Methode";

/**
 * Layout by method (UI §4.4, F-16.11): one column per method in order of first appearance, the
 * nodes of a method stacked in event order. Every node has its own cell, so nothing overlaps.
 */
export function methodLayout(
  nodes: readonly GraphNode[],
): Map<string, { x: number; y: number }> {
  const columns = new Map<string, number>();
  const filled = new Map<string, number>();
  const placed = new Map<string, { x: number; y: number }>();
  for (const node of nodes) {
    const key = node.method ?? NO_METHOD;
    if (!columns.has(key)) columns.set(key, columns.size);
    const row = filled.get(key) ?? 0;
    filled.set(key, row + 1);
    placed.set(node.id, { x: columns.get(key)! * COLUMN, y: row * ROW });
  }
  return placed;
}

/**
 * Layout by time (F-16.11): the column is the rank of the node's last update, ties in event
 * order; the row is the depth in the tree, so the structure stays readable. Every node has its
 * own column, so nothing overlaps.
 */
export function timeLayout(
  nodes: readonly GraphNode[],
): Map<string, { x: number; y: number }> {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const depth = (node: GraphNode): number => {
    let d = 0;
    // The bound stops at a parent cycle, which a well-formed graph never has.
    for (let p = node.parent; p !== null && d < nodes.length; d += 1) {
      const parent = byId.get(p);
      if (parent === undefined) break;
      p = parent.parent;
    }
    return d;
  };
  const order = nodes
    .map((node, index) => ({ node, index, t: Date.parse(node.updatedAt) }))
    .sort(
      (a, b) =>
        (Number.isNaN(a.t) || Number.isNaN(b.t) ? 0 : a.t - b.t) ||
        a.index - b.index,
    );
  return new Map(
    order.map(({ node }, rank) => [
      node.id,
      { x: rank * COLUMN, y: depth(node) * ROW },
    ]),
  );
}

/**
 * Layout by dependency (F-16.11): prerequisites sit above what needs them. A node needs its
 * children (a goal is proven from its expansions, an expansion from its subgoals) and the
 * targets of its `DEPENDS_ON` and `REUSES` edges. The row is the longest chain of
 * prerequisites, so leaves and lemmas form the top row; within a row nodes keep event order in
 * their own columns. A cycle is cut at the node where it is found again.
 */
export function dependencyLayout(
  nodes: readonly GraphNode[],
  edges: readonly GraphEdge[],
): Map<string, { x: number; y: number }> {
  const ids = new Set(nodes.map((n) => n.id));
  const needs = new Map<string, string[]>();
  const add = (from: string, to: string) => {
    if (from !== to && ids.has(from) && ids.has(to))
      needs.set(from, [...(needs.get(from) ?? []), to]);
  };
  for (const node of nodes) if (node.parent !== null) add(node.parent, node.id);
  for (const edge of edges)
    if (edge.kind === "DEPENDS_ON" || edge.kind === "REUSES")
      add(edge.source, edge.target);
  const layer = new Map<string, number>();
  const active = new Set<string>();
  const visit = (id: string): number => {
    const known = layer.get(id);
    if (known !== undefined) return known;
    if (active.has(id)) return -1;
    active.add(id);
    let value = 0;
    for (const next of needs.get(id) ?? [])
      value = Math.max(value, visit(next) + 1);
    active.delete(id);
    layer.set(id, value);
    return value;
  };
  const filled = new Map<number, number>();
  const placed = new Map<string, { x: number; y: number }>();
  for (const node of nodes) {
    const row = visit(node.id);
    const column = filled.get(row) ?? 0;
    filled.set(row, column + 1);
    placed.set(node.id, { x: column * COLUMN, y: row * ROW });
  }
  return placed;
}

/** Positions of the shown nodes in the chosen layout. */
export function layoutNodes(
  kind: LayoutKind,
  nodes: readonly GraphNode[],
  edges: readonly GraphEdge[],
): Map<string, { x: number; y: number }> {
  switch (kind) {
    case "method":
      return methodLayout(nodes);
    case "time":
      return timeLayout(nodes);
    case "dependency":
      return dependencyLayout(nodes, edges);
    default:
      return hierarchicalLayout(nodes);
  }
}

/**
 * Escalated nodes and everything below them: the branch the search skips until the escalation
 * is resolved (F-20.11, F-20.17).
 */
export function waitingNodes(
  model: ProofGraphModel,
  escalatedNodeIds: Iterable<string>,
): Set<string> {
  const children = childrenOf(model.nodes);
  const waiting = new Set<string>();
  for (const id of escalatedNodeIds) {
    waiting.add(id);
    for (const below of descendants(model, id, children)) waiting.add(below);
  }
  return waiting;
}

/** All nodes below `id` in the tree of `parent` links, without `id` itself. */
export function descendants(
  model: ProofGraphModel,
  id: string,
  children: ReadonlyMap<string | null, readonly GraphNode[]> = childrenOf(
    model.nodes,
  ),
): Set<string> {
  const found = new Set<string>();
  const stack = [id];
  while (stack.length > 0)
    for (const kid of children.get(stack.pop()!) ?? [])
      if (!found.has(kid.id)) {
        found.add(kid.id);
        stack.push(kid.id);
      }
  return found;
}

/** Order in which a status dominates the aggregate of a collapsed subtree; most urgent first. */
const AGGREGATE_ORDER: readonly ProofNodeStatus[] = [
  "REFUTED",
  "FAILED",
  "RUNNING",
  "WAITING",
  "CONJECTURED",
  "ABANDONED",
  "VERIFIED",
];

/** What a collapsed node says about the subtree it hides. */
export interface HiddenSummary {
  /** Number of hidden nodes of any kind. */
  readonly count: number;
  /** Aggregated status of the hidden goals; `null` if no goal is hidden. */
  readonly status: ProofNodeStatus | null;
  /** Hidden goals per status. */
  readonly byStatus: Partial<Record<ProofNodeStatus, number>>;
}

/**
 * Aggregate the hidden goals: `VERIFIED` only if every hidden goal is verified, otherwise the most
 * urgent status present. A goal without server status counts as `WAITING`, and so does an
 * unproven `VERIFIED` (see `goalStatus`), so the aggregate never claims more than the parts.
 */
export function summarizeHidden(
  model: ProofGraphModel,
  hidden: ReadonlySet<string>,
  status: ReadonlyMap<string, ShownStatus>,
  byId: ReadonlyMap<string, GraphNode> = new Map(
    model.nodes.map((n) => [n.id, n]),
  ),
): HiddenSummary {
  const byStatus: Partial<Record<ProofNodeStatus, number>> = {};
  for (const id of hidden)
    if (byId.get(id)?.kind === "GOAL") {
      const s = status.get(id)?.status ?? "WAITING";
      byStatus[s] = (byStatus[s] ?? 0) + 1;
    }
  return {
    count: hidden.size,
    status: AGGREGATE_ORDER.find((s) => byStatus[s] !== undefined) ?? null,
    byStatus,
  };
}

/** Status of a goal as shown; `unproven` marks a server `VERIFIED` without a checker result. */
export interface ShownStatus {
  readonly status: ProofNodeStatus;
  readonly unproven: boolean;
}

/**
 * Status of each goal from the server projection. `VERIFIED` is kept only if a step of the node
 * is `VERIFIED` with a `verification_result_id`; otherwise the goal shows `WAITING` and is marked
 * `unproven`. Expansions and counterexamples have no server status.
 */
export function goalStatus(
  server: ProofGraphResponse | null,
): Map<string, ShownStatus> {
  const shown = new Map<string, ShownStatus>();
  if (server === null) return shown;
  const proven = new Set<string>();
  for (const step of Object.values(server.graph.steps ?? {}))
    if (
      step.proof_node_id &&
      step.verification === "VERIFIED" &&
      step.verification_result_id
    )
      proven.add(step.proof_node_id);
  for (const [id, node] of Object.entries(server.graph.nodes ?? {})) {
    const status = node.status ?? "WAITING";
    shown.set(
      id,
      status === "VERIFIED" && !proven.has(id)
        ? { status: "WAITING", unproven: true }
        : { status, unproven: false },
    );
  }
  return shown;
}

/**
 * Verification grade of a goal from its proof steps (UI §4.4): `VERIFIED` if a step was verified
 * with a checker result, `REJECTED` if every step was rejected, `OPEN` if a step awaits the
 * checker, `NONE` without steps. It is a verification status, kept apart from the node status.
 */
export type VerificationGrade = "VERIFIED" | "OPEN" | "REJECTED" | "NONE";

export function verificationGrades(
  server: ProofGraphResponse | null,
): Map<string, VerificationGrade> {
  const grades = new Map<string, VerificationGrade>();
  for (const step of Object.values(server?.graph.steps ?? {})) {
    const id = step.proof_node_id;
    if (!id) continue;
    const before = grades.get(id);
    const grade: VerificationGrade =
      step.verification === "VERIFIED" && step.verification_result_id
        ? "VERIFIED"
        : step.verification === "REJECTED"
          ? "REJECTED"
          : "OPEN";
    if (
      before === undefined ||
      before === "REJECTED" ||
      (before === "OPEN" && grade === "VERIFIED")
    )
      grades.set(id, grade);
  }
  return grades;
}

/**
 * Filter of the graph (F-16.04). Empty fields do not filter. Status and verification grade
 * apply to goals only; expansions and counterexamples have neither and pass them.
 */
export interface GraphFilter {
  readonly method?: string | null;
  readonly agent?: string | null;
  readonly status?: ProofNodeStatus | null;
  readonly grade?: VerificationGrade | null;
  /** ISO timestamps; a node passes if its last change lies within. */
  readonly from?: string | null;
  readonly to?: string | null;
}

export function passesFilter(
  node: GraphNode,
  filter: GraphFilter,
  status: ReadonlyMap<string, ShownStatus>,
  grades: ReadonlyMap<string, VerificationGrade>,
): boolean {
  if (filter.method && node.method !== filter.method) return false;
  if (filter.agent && node.agent !== filter.agent) return false;
  const at = Date.parse(node.updatedAt);
  if (filter.from && !(at >= Date.parse(filter.from))) return false;
  if (filter.to && !(at <= Date.parse(filter.to))) return false;
  if (node.kind !== "GOAL") return true;
  if (
    filter.status &&
    (status.get(node.id)?.status ?? "WAITING") !== filter.status
  )
    return false;
  if (filter.grade && (grades.get(node.id) ?? "NONE") !== filter.grade)
    return false;
  return true;
}

/** Style of an edge that stands for a path through filtered nodes. */
export const SUMMARY_STYLE = {
  label: "zusammengefasst",
  description: "Pfad über ausgeblendete Knoten",
  color: "var(--color-neutral)",
  width: 1.5,
  dash: "1 5",
} as const;

export interface FlowNodeData extends Record<string, unknown> {
  label: string;
  kind: GraphNodeKind;
  method: string | null;
  agent: string | null;
  updatedAt: string;
  /** Goals only: status from the server, `null` while unknown. */
  status: ShownStatus | null;
  /** Goals only: direct subgoals (below any expansion) that are not verified. */
  openSubgoals: number | null;
  /**
   * Priority and estimated solvability of UI §4.2 from `branch.prioritized` and
   * `proof.node.assessed` (F-16.10); the node shows the estimate only as an estimate.
   */
  priority: NodePriority | null;
  estimate: NodeEstimate | null;
  /** Number of direct children, so the node can offer to collapse them. */
  childCount: number;
  /** Set while the node is collapsed: what it hides. */
  hidden: HiddenSummary | null;
  /** The node or an ancestor has an open escalation; its branch waits for an answer (F-20.17). */
  waiting?: boolean;
}

export interface FlowOptions {
  /** Nodes whose subtrees are hidden (F-16.03). */
  readonly collapsed?: ReadonlySet<string>;
  /** Show only this node and its subtree; `null` shows the whole graph. */
  readonly focus?: string | null;
  /** Node selected in any view; it is marked here as well (F-16.06). */
  readonly selected?: string | null;
  /** Hide nodes that fail the filter and summarise the paths through them (F-16.04). */
  readonly filter?: GraphFilter;
  readonly grades?: ReadonlyMap<string, VerificationGrade>;
  /** Nodes whose branch waits for the answer to an escalation (F-20.17). */
  readonly waiting?: ReadonlySet<string>;
  /** Arrangement of the shown nodes (F-16.11); collapse, focus and filter apply first. */
  readonly layout?: LayoutKind;
}

/** What React Flow shows: the laid-out nodes and the edges between them. */
export interface ProofFlow {
  nodes: Node<FlowNodeData>[];
  edges: Edge[];
}

/**
 * The flow with exactly the node `selected` marked (F-16.06). Only the nodes whose mark changes
 * are created anew and the layout is not touched, so a click does not lay out a large graph
 * again (F-16.12). Returns `flow` itself when nothing changes.
 */
export function markSelected(
  flow: ProofFlow,
  selected: string | null,
): ProofFlow {
  let changed = false;
  const nodes = flow.nodes.map((node) => {
    const mark = node.id === selected;
    if ((node.selected ?? false) === mark) return node;
    changed = true;
    return { ...node, selected: mark };
  });
  return changed ? { nodes, edges: flow.edges } : flow;
}

/** React Flow nodes and edges of the model; every edge carries its label and line pattern. */
export function toFlow(
  model: ProofGraphModel,
  status: ReadonlyMap<string, ShownStatus> = new Map(),
  {
    collapsed = new Set(),
    focus = null,
    selected = null,
    filter = {},
    grades = new Map(),
    waiting = new Set(),
    layout = "hierarchical",
  }: FlowOptions = {},
): ProofFlow {
  // Lookups are built once, so a graph with thousands of nodes stays linear (F-16.09).
  const children = childrenOf(model.nodes);
  const byId = new Map(model.nodes.map((n) => [n.id, n]));
  let shown = model.nodes;
  if (focus !== null && byId.has(focus)) {
    const keep = descendants(model, focus, children).add(focus);
    shown = shown.filter((n) => keep.has(n.id));
  }
  const hiddenBy = new Map<string, Set<string>>();
  const hidden = new Set<string>();
  for (const node of shown)
    if (collapsed.has(node.id) && !hidden.has(node.id)) {
      const below = descendants(model, node.id, children);
      hiddenBy.set(node.id, below);
      for (const id of below) hidden.add(id);
    }
  // A collapsed node inside an already hidden subtree reports nothing.
  for (const id of [...hiddenBy.keys()])
    if (hidden.has(id)) hiddenBy.delete(id);
  shown = shown.filter(
    (n) => !hidden.has(n.id) && passesFilter(n, filter, status, grades),
  );
  const visible = new Set(shown.map((n) => n.id));
  // A node whose parent is filtered out hangs below its nearest visible ancestor; the edge
  // between them stands for the filtered path and counts the nodes it skips.
  const summary: Edge[] = [];
  const lifted = shown.map((node) => {
    let parent = node.parent;
    let skipped = 0;
    while (parent !== null && !visible.has(parent)) {
      skipped += 1;
      parent = byId.get(parent)?.parent ?? null;
    }
    if (skipped === 0) return node;
    if (parent !== null)
      summary.push({
        id: `SUMMARY:${parent}->${node.id}`,
        source: parent,
        target: node.id,
        label: `${SUMMARY_STYLE.label} (${skipped})`,
        ariaLabel: `${SUMMARY_STYLE.label}, ${skipped} ausgeblendet: ${parent} → ${node.id}`,
        className: "proof-edge proof-edge-summary",
        data: { kind: "SUMMARY", skipped },
        style: {
          stroke: SUMMARY_STYLE.color,
          strokeWidth: SUMMARY_STYLE.width,
          strokeDasharray: SUMMARY_STYLE.dash,
        },
        labelStyle: { fill: SUMMARY_STYLE.color },
        markerEnd: { type: ARROW, color: SUMMARY_STYLE.color },
      });
    return { ...node, parent };
  });
  const placed = layoutNodes(layout, lifted, model.edges);
  const childCount = new Map<string, number>();
  for (const node of model.nodes)
    if (node.parent !== null)
      childCount.set(node.parent, (childCount.get(node.parent) ?? 0) + 1);
  // Direct subgoals below any expansion of a goal that are not verified.
  const openBelow = new Map<string, number>();
  for (const n of model.nodes) {
    const goal = n.parent === null ? null : byId.get(n.parent)?.parent;
    if (n.kind === "GOAL" && goal && status.get(n.id)?.status !== "VERIFIED")
      openBelow.set(goal, (openBelow.get(goal) ?? 0) + 1);
  }
  const nodes = shown.map(
    (node): Node<FlowNodeData> => ({
      id: node.id,
      type: "proof",
      selected: node.id === selected,
      position: placed.get(node.id) ?? { x: 0, y: 0 },
      data: {
        label: node.label,
        kind: node.kind,
        method: node.method,
        agent: node.agent,
        updatedAt: node.updatedAt,
        status: node.kind === "GOAL" ? (status.get(node.id) ?? null) : null,
        openSubgoals:
          node.kind === "GOAL" ? (openBelow.get(node.id) ?? 0) : null,
        priority: model.assessments?.get(node.id)?.priority ?? null,
        estimate: model.assessments?.get(node.id)?.estimate ?? null,
        childCount: childCount.get(node.id) ?? 0,
        hidden: hiddenBy.has(node.id)
          ? summarizeHidden(model, hiddenBy.get(node.id)!, status, byId)
          : null,
        waiting: waiting.has(node.id),
      },
      className: `proof-node proof-node-${node.kind.toLowerCase()}`,
    }),
  );
  const edges = model.edges
    .filter((e) => visible.has(e.source) && visible.has(e.target))
    .map((edge): Edge => {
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
        markerEnd: { type: ARROW, color: style.color },
      };
    });
  return { nodes, edges: [...edges, ...summary] };
}

/**
 * Apply one event to the server's proof graph as a delta, the way the server projection does
 * (`ProofGraphProjection`, F-16.05). A node becomes `VERIFIED` only through `proof.step.verified`
 * of one of its steps, which carries the checker's `verification_result_id`. Other events leave
 * the graph unchanged; the structure comes from `buildProofGraph`.
 */
export function applyGraphDelta(
  graph: ProofGraphResponse,
  event: EventEnvelope,
): ProofGraphResponse {
  if (event.run_id !== graph.run_id || event.sequence <= graph.sequence)
    return graph;
  const nodes = { ...graph.graph.nodes };
  const steps = { ...graph.graph.steps };
  const { payload } = event;
  const stepId = text(payload, "step_id");
  const step = stepId === null ? undefined : steps[stepId];
  if (event.type === "proof.goal.created") {
    const id = text(payload, "proof_node_id");
    const goal = text(payload, "goal");
    if (id !== null && goal !== null)
      nodes[id] = {
        goal,
        parent_node_id: text(payload, "parent_node_id"),
        status: "WAITING",
      };
  } else if (event.type === "proof.step.proposed" && stepId !== null) {
    steps[stepId] = {
      attempt_id: text(payload, "attempt_id") ?? "",
      tactic: text(payload, "tactic") ?? "",
      proof_node_id: event.proof_node_id ?? null,
      accepted: false,
      verification: "OPEN",
      verification_result_id: null,
      verified_by: [],
    };
  } else if (event.type === "proof.step.accepted" && step && stepId) {
    steps[stepId] = { ...step, accepted: true };
  } else if (event.type === "proof.step.verified" && step && stepId) {
    const result = text(payload, "verification_result_id");
    if (result !== null) {
      steps[stepId] = {
        ...step,
        verification: "VERIFIED",
        verification_result_id: result,
        verified_by: [...(step.verified_by ?? []), result],
      };
      const node = step.proof_node_id ? nodes[step.proof_node_id] : undefined;
      if (node && step.proof_node_id)
        nodes[step.proof_node_id] = { ...node, status: "VERIFIED" };
    }
  } else if (event.type === "proof.step.rejected" && step && stepId) {
    steps[stepId] = { ...step, verification: "REJECTED" };
  } else if (event.type === REVOKED_TYPE) {
    const result = text(payload, "verification_result_id") ?? "";
    const withdrawn = Object.entries(steps).filter(([, s]) =>
      s.verified_by?.includes(result),
    );
    for (const [id, s] of withdrawn) {
      const rest = (s.verified_by ?? []).filter((r) => r !== result);
      steps[id] = { ...s, verified_by: rest };
      if (s.verification_result_id !== result) continue;
      steps[id] = {
        ...steps[id]!,
        verification: rest.length > 0 ? "VERIFIED" : "OPEN",
        verification_result_id: rest.at(-1) ?? null,
      };
    }
    for (const [, { proof_node_id: nodeId }] of withdrawn) {
      const node = nodeId ? nodes[nodeId] : undefined;
      const proven = Object.values(steps).some(
        (s) => s.proof_node_id === nodeId && s.verification === "VERIFIED",
      );
      if (node && nodeId && !proven)
        nodes[nodeId] = { ...node, status: "WAITING" };
    }
  }
  return {
    ...graph,
    sequence: event.sequence,
    graph: { ...graph.graph, nodes, steps },
  };
}

/** From this many nodes on, the graph opens with deep subtrees summarised (UI §18.1; F-16.09). */
export const LARGE_GRAPH = 500;

/** Depth below which subtrees of a large graph start collapsed; the root is depth 0. */
export const DEFAULT_DEPTH = 3;

/**
 * Nodes collapsed when a graph is first shown: none for a small graph; for a large one every
 * node at `DEFAULT_DEPTH` that has children, so the first view stays small and each collapsed
 * node still reports what it hides.
 */
export function defaultCollapsed(model: ProofGraphModel): Set<string> {
  return model.nodes.length < LARGE_GRAPH
    ? new Set()
    : collapseBelow(model, null);
}

/**
 * Nodes `DEFAULT_DEPTH` levels below `id` (below the roots for `null`) that have children. A
 * large graph collapses them when `id` is expanded, so expanding never opens thousands of nodes
 * at once.
 */
export function collapseBelow(
  model: ProofGraphModel,
  id: string | null,
): Set<string> {
  const children = childrenOf(model.nodes);
  let level: readonly (string | null)[] = [id];
  for (let d = 0; d < DEFAULT_DEPTH; d++)
    level = level.flatMap((n) => (children.get(n) ?? []).map((c) => c.id));
  if (id === null)
    level = level.flatMap((n) => (children.get(n) ?? []).map((c) => c.id));
  return new Set(
    level.filter(
      (n): n is string => n !== null && (children.get(n) ?? []).length > 0,
    ),
  );
}
