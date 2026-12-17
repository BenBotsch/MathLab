import "@xyflow/react/dist/style.css";
import { eventsUntil, replayGraph } from "../replay";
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
  collapseBelow,
  defaultCollapsed,
  LARGE_GRAPH,
  EDGE_KINDS,
  EDGE_STYLE,
  goalStatus,
  LAYOUTS,
  markSelected,
  SUMMARY_STYLE,
  toFlow,
  verificationGrades,
  waitingNodes,
  type GraphFilter,
  type LayoutKind,
  type ProofGraphModel,
  type VerificationGrade,
} from "../proofGraph";
import { openEscalations } from "../escalations";
import { NODE_STATUSES, type NodeStatus } from "../theme/tokens";
import { STATUS_LABEL } from "./NodeStatusBadge";
import { ProofGraphMenu } from "./ProofGraphMenu";
import type { DetailSection } from "../proofGraphMenu";
import { loadProjection, project, type EventProjection } from "../state";
import { createBatcher } from "../updateBatch";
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
      <li data-kind="SUMMARY">
        <svg width="40" height="10" aria-hidden="true">
          <line
            x1="0"
            y1="5"
            x2="40"
            y2="5"
            stroke={SUMMARY_STYLE.color}
            strokeWidth={SUMMARY_STYLE.width}
            strokeDasharray={SUMMARY_STYLE.dash}
          />
        </svg>
        <strong>{SUMMARY_STYLE.label}</strong>
        <span className="placeholder"> {SUMMARY_STYLE.description}</span>
      </li>
    </ul>
  );
}

const GRADE_LABEL: Record<VerificationGrade, string> = {
  VERIFIED: "Formal geprüft",
  OPEN: "Prüfung offen",
  REJECTED: "Abgelehnt",
  NONE: "Kein Schritt",
};

/** `datetime-local` value as ISO timestamp in the browser's time zone; empty stays `null`. */
function isoOf(local: string): string | null {
  const date = new Date(local);
  return local === "" || Number.isNaN(date.getTime())
    ? null
    : date.toISOString();
}

/** Filter bar of the graph: method, agent, status, verification grade and time window. */
export function GraphFilterBar({
  model,
  filter,
  onChange,
}: {
  model: ProofGraphModel;
  filter: GraphFilter;
  onChange: (filter: GraphFilter) => void;
}) {
  const distinct = (key: "method" | "agent") =>
    [...new Set(model.nodes.map((n) => n[key]))]
      .filter((v): v is string => v !== null)
      .sort();
  const choice = (
    label: string,
    value: string | null | undefined,
    options: readonly (readonly [string, string])[],
    set: (value: string | null) => GraphFilter,
  ) => (
    <label>
      {label}{" "}
      <select
        value={value ?? ""}
        onChange={(e) => onChange(set(e.target.value || null))}
      >
        <option value="">Alle</option>
        {options.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <fieldset className="graph-filter">
      <legend>Filter</legend>
      {choice(
        "Methode",
        filter.method,
        distinct("method").map((m) => [m, m] as const),
        (method) => ({ ...filter, method }),
      )}
      {choice(
        "Agent",
        filter.agent,
        distinct("agent").map((a) => [a, a] as const),
        (agent) => ({ ...filter, agent }),
      )}
      {choice(
        "Status",
        filter.status,
        NODE_STATUSES.map((s) => [s, STATUS_LABEL[s]] as const),
        (status) => ({ ...filter, status: status as NodeStatus | null }),
      )}
      {choice(
        "Verifikationsgrad",
        filter.grade,
        (Object.keys(GRADE_LABEL) as VerificationGrade[]).map(
          (g) => [g, GRADE_LABEL[g]] as const,
        ),
        (grade) => ({ ...filter, grade: grade as VerificationGrade | null }),
      )}
      <label>
        Geändert ab{" "}
        <input
          type="datetime-local"
          onChange={(e) => onChange({ ...filter, from: isoOf(e.target.value) })}
        />
      </label>
      <label>
        bis{" "}
        <input
          type="datetime-local"
          onChange={(e) => onChange({ ...filter, to: isoOf(e.target.value) })}
        />
      </label>
    </fieldset>
  );
}

/** Proof search graph of the given events with the server's node status (UI §4.1, §4.2). */
export function ProofGraphView({
  events,
  server = null,
  selectedNodeId = null,
  onSelectNode,
  runId = null,
  fetchFn = fetch,
  onOpenDetail,
}: {
  events: readonly EventEnvelope[];
  /** Run the context menu sends commands to; `null` offers only the detail views (F-16.07). */
  runId?: string | null;
  fetchFn?: typeof fetch;
  onOpenDetail?: ((nodeId: string, section: DetailSection) => void) | undefined;
  server?: ProofGraphResponse | null;
  /** Node selected in any view (F-16.06); the graph marks it. */
  selectedNodeId?: string | null;
  /** A click selects the node for all views and opens it in the inspector. */
  onSelectNode?: ((nodeId: string | null) => void) | undefined;
}) {
  // `null` until the user collapses or expands a node: then a large graph starts summarised.
  const [chosen, setChosen] = useState<ReadonlySet<string> | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [filter, setFilter] = useState<GraphFilter>({});
  const [layout, setLayout] = useState<LayoutKind>("hierarchical");
  const [menu, setMenu] = useState<{
    nodeId: string;
    position: { x: number; y: number } | null;
  } | null>(null);
  const model = useMemo(() => buildProofGraph(events), [events]);
  const waiting = useMemo(
    () =>
      waitingNodes(
        model,
        openEscalations(events).map((e) => e.nodeId),
      ),
    [model, events],
  );
  const collapsed = useMemo(
    () => chosen ?? defaultCollapsed(model),
    [chosen, model],
  );
  const toggle = useCallback(
    (id: string) =>
      setChosen((old) => {
        const next = new Set(old ?? defaultCollapsed(model));
        if (!next.delete(id)) next.add(id);
        else if (model.nodes.length >= LARGE_GRAPH)
          // Expanding in a large graph opens only the next levels (F-16.09).
          for (const deeper of collapseBelow(model, id)) next.add(deeper);
        return next;
      }),
    [model],
  );
  // The selection is marked afterwards: a click does not lay out the whole graph again.
  const laidOut = useMemo(
    () =>
      toFlow(model, goalStatus(server), {
        collapsed,
        focus,
        filter,
        grades: verificationGrades(server),
        waiting,
        layout,
      }),
    [model, server, collapsed, focus, filter, waiting, layout],
  );
  const flow = useMemo(
    () => markSelected(laidOut, selectedNodeId),
    [laidOut, selectedNodeId],
  );
  const focused = focus !== null && flow.nodes.some((n) => n.id === focus);
  const menuNode =
    menu === null ? undefined : model.nodes.find((n) => n.id === menu.nodeId);
  const selectedNode =
    selectedNodeId === null
      ? undefined
      : model.nodes.find((n) => n.id === selectedNodeId);
  return (
    <section className="proof-graph" aria-label="Proof Search Graph">
      <h3>Beweisgraph</h3>
      <EdgeLegend />
      {model.nodes.length > 0 && (
        <>
          <GraphFilterBar model={model} filter={filter} onChange={setFilter} />
          <label className="graph-layout">
            Layout{" "}
            <select
              value={layout}
              onChange={(e) => setLayout(e.target.value as LayoutKind)}
            >
              {LAYOUTS.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.label}
                </option>
              ))}
            </select>
          </label>
        </>
      )}
      {focused && (
        <p className="proof-graph-focus">
          Fokus auf Teilgraph{" "}
          <button type="button" onClick={() => setFocus(null)}>
            Ganzen Graphen zeigen
          </button>
        </p>
      )}
      {flow.nodes.length === 0 ? (
        <p className="placeholder">
          {model.nodes.length === 0
            ? "Noch keine Knoten im Beweisgraphen."
            : "Kein Knoten passt zum Filter."}
        </p>
      ) : (
        <div className="proof-graph-canvas">
          <ToggleCollapse.Provider value={toggle}>
            <ReactFlow
              // A new focus or layout mounts a new canvas, so fitView frames what is shown.
              key={`${layout}:${focused ? focus : ""}`}
              nodes={flow.nodes}
              edges={flow.edges}
              nodeTypes={NODE_TYPES}
              fitView
              // Only nodes and edges inside the viewport reach the DOM (UI §18.1; F-16.09).
              onlyRenderVisibleElements
              nodesConnectable={false}
              zoomOnDoubleClick={false}
              onNodeClick={(_, node) => onSelectNode?.(node.id)}
              onPaneClick={() => onSelectNode?.(null)}
              onNodeDoubleClick={(_, node) => setFocus(node.id)}
              onNodeContextMenu={(event, node) => {
                event.preventDefault();
                setMenu({
                  nodeId: node.id,
                  position: { x: event.clientX, y: event.clientY },
                });
              }}
            >
              <Background />
              <Controls />
            </ReactFlow>
          </ToggleCollapse.Provider>
        </div>
      )}
      {selectedNode && menuNode === undefined && (
        // Keyboard path to the context menu of the selected node (F-16.07).
        <button
          type="button"
          className="proof-graph-menu-open"
          onClick={() => setMenu({ nodeId: selectedNode.id, position: null })}
        >
          Aktionen für Knoten
        </button>
      )}
      {menuNode && (
        <ProofGraphMenu
          key={menuNode.id}
          node={menuNode}
          runId={runId}
          fetchFn={fetchFn}
          position={menu?.position ?? null}
          onOpenDetail={onOpenDetail}
          onClose={() => setMenu(null)}
        />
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
  onOpenDetail,
  at = null,
}: {
  onOpenDetail?: ((nodeId: string, section: DetailSection) => void) | undefined;
  runId: string;
  fetchFn?: typeof fetch;
  retryMs?: number;
  /** Replay sequence (F-19.06); the graph is rebuilt from the events up to it. */
  at?: number | null;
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
    // At a high event rate the view takes the events in batches, a few times per second (UI
    // §18.1; F-16.12). Every event still reaches the projection; only the redraw is aggregated.
    const batch = createBatcher<EventEnvelope>((events) => {
      if (current === null || reloading || signal.aborted) return;
      const projection = project(current.projection, events);
      if (projection.gapAfter !== null) void reload();
      else if (projection !== current.projection)
        show({
          projection,
          server: events.reduce(applyGraphDelta, current.server),
        });
    });
    const onEvent = (_: number, event?: EventEnvelope) => {
      if (current === null || reloading) return;
      if (event === undefined) {
        batch.cancel();
        void reload();
        return;
      }
      batch.push(event);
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
    return () => {
      batch.cancel();
      controller.abort();
    };
  }, [runId, fetchFn, retryMs]);
  if (failed) return <p role="alert">Beweisgraph nicht ladbar</p>;
  if (data === null) return <p>Lade Beweisgraph …</p>;
  const events = eventsUntil(data.projection.events, at);
  return (
    <ProofGraphView
      events={events}
      server={at === null ? data.server : replayGraph(runId, events)}
      selectedNodeId={selectedNodeId}
      onSelectNode={onSelectNode}
      // Commands act on the live run, never on a replayed state.
      runId={at === null ? runId : null}
      fetchFn={fetchFn}
      onOpenDetail={onOpenDetail}
    />
  );
}
