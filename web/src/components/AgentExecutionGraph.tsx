import { useEffect, useMemo, useState } from "react";
import { getAgentGraph, type AgentGraphResponse } from "../api";
import {
  AGENT_EDGE_KINDS,
  AGENT_EDGE_STYLE,
  BOX,
  layoutAgentGraph,
} from "../agentGraph";

/** Legend of the four operational edge kinds: line sample and German label. */
function AgentEdgeLegend() {
  return (
    <ul className="edge-legend" aria-label="Kantenarten Agentengraph">
      {AGENT_EDGE_KINDS.map((kind) => {
        const style = AGENT_EDGE_STYLE[kind];
        return (
          <li key={kind} data-kind={kind}>
            <svg width="40" height="10" aria-hidden="true">
              <line
                x1="0"
                y1="5"
                x2="40"
                y2="5"
                stroke={style.color}
                strokeWidth={2}
                strokeDasharray={style.dash}
              />
            </svg>
            <strong>{style.label}</strong>
            <span className="placeholder"> {style.description}</span>
          </li>
        );
      })}
    </ul>
  );
}

const PAD = 24;

/** Agent execution graph as plain SVG (UI §5.1), apart from the proof graph canvas. */
export function AgentExecutionGraphView({
  graph,
}: {
  graph: AgentGraphResponse;
}) {
  const layout = useMemo(() => layoutAgentGraph(graph), [graph]);
  if (layout.nodes.length === 0)
    return <p className="placeholder">Noch keine Agentenausführungen.</p>;
  const at = new Map(layout.nodes.map((n) => [n.id, n]));
  return (
    <>
      <AgentEdgeLegend />
      <svg
        className="agent-graph"
        role="img"
        aria-label="Agent Execution Graph"
        width={layout.width + 2 * PAD}
        height={layout.height + 2 * PAD}
      >
        <defs>
          <marker
            id="agent-arrow"
            viewBox="0 0 10 10"
            refX="10"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M0,0 L10,5 L0,10 z" fill="context-stroke" />
          </marker>
        </defs>
        <g transform={`translate(${PAD},${PAD})`}>
          {layout.edges.map((edge) => {
            const s = at.get(edge.source);
            const t = at.get(edge.target);
            if (!s || !t) return null;
            const style = AGENT_EDGE_STYLE[edge.kind];
            const down = t.y >= s.y;
            const x1 = s.x + BOX.width / 2;
            const y1 = down ? s.y + BOX.height : s.y;
            const x2 = t.x + BOX.width / 2;
            const y2 = down ? t.y : t.y + BOX.height;
            // Results and data flow bend aside so they do not cover the assignment.
            const bend =
              edge.kind === "RESULT" || edge.kind === "DATA_FLOW" ? 30 : 0;
            const mx = (x1 + x2) / 2 + bend;
            const my = (y1 + y2) / 2;
            return (
              <g
                key={`${edge.kind}:${edge.source}:${edge.target}`}
                className="agent-edge"
                data-kind={edge.kind}
              >
                <title>{style.label}</title>
                <path
                  d={`M${x1},${y1} Q${mx},${my} ${x2},${y2}`}
                  fill="none"
                  stroke={style.color}
                  strokeWidth={2}
                  strokeDasharray={style.dash}
                  markerEnd="url(#agent-arrow)"
                />
                <text className="agent-edge-label" x={mx - bend / 2} y={my}>
                  {style.label}
                </text>
              </g>
            );
          })}
          {layout.nodes.map((node) => (
            <g
              key={node.id}
              className="agent-graph-node"
              data-execution={node.id}
              transform={`translate(${node.x},${node.y})`}
            >
              <rect width={BOX.width} height={BOX.height} rx={22} />
              <text x={BOX.width / 2} y={18} textAnchor="middle">
                {node.agentId}
              </text>
              <text
                className="agent-graph-task"
                x={BOX.width / 2}
                y={34}
                textAnchor="middle"
              >
                {node.taskId ?? "ohne Aufgabe"}
              </text>
            </g>
          ))}
        </g>
      </svg>
    </>
  );
}

/** Loads the graph of a run from the API and reloads it whenever `version` changes. */
export function AgentExecutionGraph({
  runId,
  version,
  fetchFn = fetch,
}: {
  runId: string;
  /** E.g. the number of events seen so far, so new agents appear without reloading. */
  version: number;
  fetchFn?: typeof fetch;
}) {
  const [graph, setGraph] = useState<AgentGraphResponse | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    getAgentGraph(runId, fetchFn).then(
      (g) => {
        if (!live) return;
        setGraph(g);
        setFailed(false);
      },
      () => {
        if (live) setFailed(true);
      },
    );
    return () => {
      live = false;
    };
  }, [runId, version, fetchFn]);
  return (
    <section
      className="agent-execution-graph"
      aria-label="Agent Execution Graph"
    >
      <h3>Ausführungsgraph</h3>
      <p className="placeholder">
        Operative Ausführung, keine mathematische Beweislogik.
      </p>
      {failed && <p role="alert">Ausführungsgraph nicht ladbar</p>}
      {graph && <AgentExecutionGraphView graph={graph} />}
    </section>
  );
}
