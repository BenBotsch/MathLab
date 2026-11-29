import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow } from "@xyflow/react";
import { useEffect, useMemo, useState } from "react";
import type { EventEnvelope } from "../api";
import { buildProofGraph, EDGE_KINDS, EDGE_STYLE, toFlow } from "../proofGraph";
import { loadProjection } from "../state";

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

/** Proof search graph of the given events (UI §4.1). */
export function ProofGraphView({
  events,
}: {
  events: readonly EventEnvelope[];
}) {
  const flow = useMemo(() => toFlow(buildProofGraph(events)), [events]);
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

/** Loads the run's events from the server and shows its proof graph. */
export function ProofGraph({
  runId,
  fetchFn = fetch,
}: {
  runId: string;
  fetchFn?: typeof fetch;
}) {
  const [events, setEvents] = useState<readonly EventEnvelope[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    setEvents(null);
    setFailed(false);
    loadProjection(runId, fetchFn).then(
      (projection) => active && setEvents(projection.events),
      () => active && setFailed(true),
    );
    return () => {
      active = false;
    };
  }, [runId, fetchFn]);
  if (failed) return <p role="alert">Beweisgraph nicht ladbar</p>;
  if (events === null) return <p>Lade Beweisgraph …</p>;
  return <ProofGraphView events={events} />;
}
