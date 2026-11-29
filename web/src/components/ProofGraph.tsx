import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow } from "@xyflow/react";
import { useEffect, useMemo, useState } from "react";
import {
  getProofGraph,
  type EventEnvelope,
  type ProofGraphResponse,
} from "../api";
import {
  buildProofGraph,
  EDGE_KINDS,
  EDGE_STYLE,
  goalStatus,
  toFlow,
} from "../proofGraph";
import { loadProjection } from "../state";
import { ProofNode } from "./ProofNode";

const NODE_TYPES = { proof: ProofNode };

/** Legend of the five edge kinds: line sample and label, so colour is never the only cue. */
export function EdgeLegend() {
  return (
    <ul className="edge-legend" aria-label="Kantenarten">
      {EDGE_KINDS.map((kind) => {
        const style = EDGE_STYLE[kind];
        return (
          <li key={kind} data-kind={kind}>
            <svg width="40" height="10" aria-hidden="true">
              <line
                x1="0"
                y1="5"
                x2="40"
                y2="5"
                stroke={style.color}
                strokeWidth={style.width}
                strokeDasharray={style.dash}
              />
            </svg>
            <strong>{style.label}</strong> <code>{kind}</code>
            <span className="placeholder"> {style.description}</span>
          </li>
        );
      })}
    </ul>
  );
}

/** Proof search graph of the given events with the server's node status (UI §4.1, §4.2). */
export function ProofGraphView({
  events,
  server = null,
}: {
  events: readonly EventEnvelope[];
  server?: ProofGraphResponse | null;
}) {
  const flow = useMemo(
    () => toFlow(buildProofGraph(events), goalStatus(server)),
    [events, server],
  );
  return (
    <section className="proof-graph" aria-label="Proof Search Graph">
      <h3>Beweisgraph</h3>
      <EdgeLegend />
      {flow.nodes.length === 0 ? (
        <p className="placeholder">Noch keine Knoten im Beweisgraphen.</p>
      ) : (
        <div className="proof-graph-canvas">
          <ReactFlow
            nodes={flow.nodes}
            edges={flow.edges}
            nodeTypes={NODE_TYPES}
            fitView
            nodesConnectable={false}
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>
      )}
    </section>
  );
}

/** Loads the run's events and proof-graph status from the server and shows the graph. */
export function ProofGraph({
  runId,
  fetchFn = fetch,
}: {
  runId: string;
  fetchFn?: typeof fetch;
}) {
  const [data, setData] = useState<{
    events: readonly EventEnvelope[];
    server: ProofGraphResponse;
  } | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    setData(null);
    setFailed(false);
    Promise.all([
      loadProjection(runId, fetchFn),
      getProofGraph(runId, fetchFn),
    ]).then(
      ([projection, server]) =>
        active && setData({ events: projection.events, server }),
      () => active && setFailed(true),
    );
    return () => {
      active = false;
    };
  }, [runId, fetchFn]);
  if (failed) return <p role="alert">Beweisgraph nicht ladbar</p>;
  if (data === null) return <p>Lade Beweisgraph …</p>;
  return <ProofGraphView events={data.events} server={data.server} />;
}
