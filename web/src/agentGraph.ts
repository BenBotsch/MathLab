// Agent execution graph (UI §5, §5.1; F-18.03): layered layout of the executions and
// operational edges the server derives. It shows the execution, not the proof logic, so it
// shares neither node shapes nor edge kinds with the proof graph; no kind is a `DEPENDS_ON`.

import type { AgentEdgeKind, AgentGraphResponse } from "./api";

export const AGENT_EDGE_KINDS: readonly AgentEdgeKind[] = [
  "ASSIGNMENT",
  "RESULT",
  "DATA_FLOW",
  "DEPENDENCY",
];

export const AGENT_EDGE_STYLE: Record<
  AgentEdgeKind,
  { label: string; description: string; color: string; dash?: string }
> = {
  ASSIGNMENT: {
    label: "Auftrag",
    description: "Aufgabe an die ausführende Instanz übergeben",
    color: "var(--color-primary)",
  },
  RESULT: {
    label: "Ergebnis",
    description: "Abgeschlossene Aufgabe liefert ihr Ergebnis zurück",
    color: "var(--color-success)",
    dash: "6 3",
  },
  DATA_FLOW: {
    label: "Datenfluss",
    description: "Ziel eines Agenten von einem anderen bearbeitet",
    color: "var(--color-discovery)",
    dash: "2 3",
  },
  DEPENDENCY: {
    label: "Abhängigkeit (Ablauf)",
    description: "Reihenfolge im Workflow, keine mathematische Abhängigkeit",
    color: "var(--color-text-muted)",
    dash: "8 3 2 3",
  },
};

export const LAYER_GAP = 90;
export const COLUMN_GAP = 190;
export const BOX = { width: 160, height: 44 };

export interface PlacedExecution {
  id: string;
  agentId: string;
  taskId: string | null;
  x: number;
  y: number;
}

export interface AgentGraphLayout {
  nodes: PlacedExecution[];
  edges: { kind: AgentEdgeKind; source: string; target: string }[];
  width: number;
  height: number;
}

/**
 * Layers executions by the longest path over assignment and workflow-order edges. Both point
 * from an earlier to a later started execution, and the server lists executions in start order,
 * so one pass in that order suffices. Results and data flow do not move a node. Edges to
 * unknown executions are dropped.
 */
export function layoutAgentGraph(graph: AgentGraphResponse): AgentGraphLayout {
  const executions = graph.executions ?? [];
  const known = new Set(executions.map((e) => e.execution_id));
  const edges = (graph.edges ?? []).filter(
    (e) => known.has(e.source) && known.has(e.target),
  );
  const layer = new Map<string, number>();
  for (const execution of executions) {
    const id = execution.execution_id;
    let depth = 0;
    for (const e of edges) {
      const ordering = e.kind === "ASSIGNMENT" || e.kind === "DEPENDENCY";
      const above = layer.get(e.source);
      if (e.target === id && ordering && above !== undefined)
        depth = Math.max(depth, above + 1);
    }
    layer.set(id, depth);
  }
  const perLayer = new Map<number, number>();
  const nodes = executions.map((execution) => {
    const depth = layer.get(execution.execution_id) ?? 0;
    const column = perLayer.get(depth) ?? 0;
    perLayer.set(depth, column + 1);
    return {
      id: execution.execution_id,
      agentId: execution.agent_id,
      taskId: execution.task_id ?? null,
      x: column * COLUMN_GAP,
      y: depth * LAYER_GAP,
    };
  });
  const columns = Math.max(1, ...perLayer.values());
  const layers = Math.max(1, perLayer.size);
  return {
    nodes,
    edges,
    width: (columns - 1) * COLUMN_GAP + BOX.width,
    height: (layers - 1) * LAYER_GAP + BOX.height,
  };
}
