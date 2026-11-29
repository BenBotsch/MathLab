import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow } from "@xyflow/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  getProofGraph,
  watchRun,
  type EventEnvelope,
  type ProofGraphResponse,
} from "../api";
import {
  applyGraphDelta,
  buildProofGraph,
  EDGE_KINDS,
  EDGE_STYLE,
  goalStatus,
  toFlow,
} from "../proofGraph";
import { loadProjection, project, type EventProjection } from "../state";
import { ProofNode, ToggleCollapse } from "./ProofNode";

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
  selectedNodeId = null,
  onSelectNode,
}: {
  events: readonly EventEnvelope[];
  server?: ProofGraphResponse | null;
  /** Node selected in any view (F-16.06); the graph marks it. */
  selectedNodeId?: string | null;
  /** A click selects the node for all views and opens it in the inspector. */
  onSelectNode?: ((nodeId: string | null) => void) | undefined;
}) {
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set());
  const [focus, setFocus] = useState<string | null>(null);
  const toggle = useCallback(
    (id: string) =>
      setCollapsed((old) => {
        const next = new Set(old);
        if (!next.delete(id)) next.add(id);
        return next;
      }),
    [],
  );
  const flow = useMemo(
    () =>
      toFlow(buildProofGraph(events), goalStatus(server), {
        collapsed,
        focus,
        selected: selectedNodeId,
      }),
    [events, server, collapsed, focus, selectedNodeId],
  );
  const focused = focus !== null && flow.nodes.some((n) => n.id === focus);
  return (
    <section className="proof-graph" aria-label="Proof Search Graph">
      <h3>Beweisgraph</h3>
      <EdgeLegend />
      {focused && (
        <p className="proof-graph-focus">
          Fokus auf Teilgraph{" "}
          <button type="button" onClick={() => setFocus(null)}>
            Ganzen Graphen zeigen
          </button>
        </p>
      )}
      {flow.nodes.length === 0 ? (
        <p className="placeholder">Noch keine Knoten im Beweisgraphen.</p>
      ) : (
        <div className="proof-graph-canvas">
          <ToggleCollapse.Provider value={toggle}>
            <ReactFlow
              // A new focus mounts a new canvas, so fitView frames the shown subgraph.
              key={focused ? focus : ""}
              nodes={flow.nodes}
              edges={flow.edges}
              nodeTypes={NODE_TYPES}
              fitView
              nodesConnectable={false}
              zoomOnDoubleClick={false}
              onNodeClick={(_, node) => onSelectNode?.(node.id)}
              onPaneClick={() => onSelectNode?.(null)}
              onNodeDoubleClick={(_, node) => setFocus(node.id)}
            >
              <Background />
              <Controls />
            </ReactFlow>
          </ToggleCollapse.Provider>
        </div>
      )}
    </section>
  );
}

interface Loaded {
  readonly projection: EventProjection;
  readonly server: ProofGraphResponse;
}

/**
 * Read the server graph first and the events after it, then fold the newer events into the
 * graph, so both stand at the same sequence.
 */
async function loadGraph(
  runId: string,
  fetchFn: typeof fetch,
): Promise<Loaded> {
  const server = await getProofGraph(runId, fetchFn);
  const projection = await loadProjection(runId, fetchFn);
  return {
    projection,
    server: projection.events.reduce(applyGraphDelta, server),
  };
}

/**
 * Loads the run's events and proof-graph status, then follows the event stream and applies
 * each event as a delta (F-16.05), so a verified step updates its node without a reload. A
 * message without envelope or a skipped sequence reloads both from the server.
 */
export function ProofGraph({
  runId,
  fetchFn = fetch,
  retryMs,
  selectedNodeId = null,
  onSelectNode,
}: {
  runId: string;
  fetchFn?: typeof fetch;
  retryMs?: number;
  selectedNodeId?: string | null;
  onSelectNode?: ((nodeId: string | null) => void) | undefined;
}) {
  const [data, setData] = useState<Loaded | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    // The effect owns the current state; React state only mirrors it for rendering.
    let current: Loaded | null = null;
    let reloading = false;
    const show = (next: Loaded) => {
      current = next;
      if (!signal.aborted) setData(next);
    };
    const reload = async (): Promise<Loaded | null> => {
      if (reloading) return null;
      reloading = true;
      try {
        const loaded = await loadGraph(runId, fetchFn);
        show(loaded);
        return loaded;
      } catch {
        if (!signal.aborted) setFailed(true);
        return null;
      } finally {
        reloading = false;
      }
    };
    const onEvent = (_: number, event?: EventEnvelope) => {
      if (current === null || reloading) return;
      if (event === undefined) {
        void reload();
        return;
      }
      const projection = project(current.projection, [event]);
      if (projection.gapAfter !== null) void reload();
      else if (projection !== current.projection)
        show({ projection, server: applyGraphDelta(current.server, event) });
    };
    setData(null);
    setFailed(false);
    void reload().then((loaded) => {
      if (loaded === null || signal.aborted) return;
      void watchRun(
        runId,
        onEvent,
        signal,
        fetchFn,
        retryMs,
        loaded.projection.lastSequence,
      );
    });
    return () => controller.abort();
  }, [runId, fetchFn, retryMs]);
  if (failed) return <p role="alert">Beweisgraph nicht ladbar</p>;
  if (data === null) return <p>Lade Beweisgraph …</p>;
  return (
    <ProofGraphView
      events={data.projection.events}
      server={data.server}
      selectedNodeId={selectedNodeId}
      onSelectNode={onSelectNode}
    />
  );
}
