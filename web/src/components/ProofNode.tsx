import {
  Handle,
  Position,
  useStore,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import { compactNode, useDetailLevel } from "../detailLevel";
import type { NodeStatus } from "../theme/tokens";
import { createContext, memo, useContext } from "react";
import type { FlowNodeData, GraphNodeKind } from "../proofGraph";
import { NodeStatusBadge, STATUS_LABEL } from "./NodeStatusBadge";
import { Button } from "./ui/Button";

const PRIORITY_LABEL = {
  LOW: "niedrig",
  NORMAL: "normal",
  HIGH: "hoch",
} as const;

/** Where an estimate comes from; it stays an estimate either way (F-16.10). */
const BASIS_LABEL = {
  MODEL_ESTIMATE: "Modell",
  HEURISTIC: "Heuristik",
} as const;

/** Below this zoom a node shows only title, kind and status (UI §4.2). */
export const COMPACT_ZOOM = 0.6;

const KIND_LABEL: Record<GraphNodeKind, string> = {
  GOAL: "Ziel",
  EXPANSION: "Expansion",
  COUNTEREXAMPLE: "Gegenbeispiel",
};

function time(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? iso
    : date.toLocaleTimeString("de-DE", { hour12: false });
}

/** Collapse toggle of the graph; `ProofGraphView` provides it, a bare card has none. */
export const ToggleCollapse = createContext<((id: string) => void) | null>(
  null,
);

/** Collapse button and, while collapsed, the count and aggregated status of hidden nodes. */
function CollapseControl({ id, data }: { id: string; data: FlowNodeData }) {
  const toggle = useContext(ToggleCollapse);
  if (data.childCount === 0 && data.hidden === null) return null;
  const { hidden } = data;
  return (
    <div className="proof-node-collapse">
      {toggle && (
        <Button
          className="nodrag"
          aria-expanded={hidden === null}
          onClick={() => toggle(id)}
        >
          {hidden === null ? "Einklappen" : "Ausklappen"}
        </Button>
      )}
      {hidden !== null && (
        <span
          className="proof-node-hidden"
          title={Object.entries(hidden.byStatus)
            .map(([s, n]) => `${STATUS_LABEL[s as NodeStatus]}: ${n}`)
            .join(", ")}
        >
          {hidden.count} verborgen
          {hidden.status && <NodeStatusBadge status={hidden.status} />}
        </span>
      )}
    </div>
  );
}

/** Content of a proof node; `compact` is the zoomed-out form with title, kind and status. */
export function ProofNodeCard({
  id = "",
  data,
  compact,
}: {
  id?: string;
  data: FlowNodeData;
  compact: boolean;
}) {
  return (
    <div className="proof-node-card" data-compact={compact || undefined}>
      <div className="proof-node-head">
        <span className="proof-node-kind">{KIND_LABEL[data.kind]}</span>
        {data.status && <NodeStatusBadge status={data.status.status} />}
      </div>
      <div className="proof-node-title" title={data.label}>
        {data.label}
      </div>
      {data.status?.unproven && (
        <div className="proof-node-warning" role="note">
          Als verifiziert gemeldet, aber ohne Prüfnachweis
        </div>
      )}
      {data.waiting && (
        <div className="proof-node-waiting" role="note">
          Wartet auf Antwort
        </div>
      )}
      <CollapseControl id={id} data={data} />
      {!compact && (
        <dl className="proof-node-meta">
          {data.method && (
            <>
              <dt>Methode</dt>
              <dd>{data.method}</dd>
            </>
          )}
          {data.openSubgoals !== null && (
            <>
              <dt>Offene Teilziele</dt>
              <dd>{data.openSubgoals}</dd>
            </>
          )}
          {data.priority !== null && (
            <>
              <dt>Priorität</dt>
              <dd title={data.priority.reason ?? undefined}>
                {PRIORITY_LABEL[data.priority.level]}
              </dd>
            </>
          )}
          {data.estimate !== null && (
            <>
              <dt>Lösbarkeit (Schätzung)</dt>
              <dd>
                ca. {Math.round(data.estimate.value * 100)} %{" "}
                <span className="proof-node-source">
                  ({BASIS_LABEL[data.estimate.basis]}: {data.estimate.estimator}
                  )
                </span>
              </dd>
            </>
          )}
          {data.agent && (
            <>
              <dt>Agent</dt>
              <dd>{data.agent}</dd>
            </>
          )}
          <dt>Geändert</dt>
          <dd>
            <time dateTime={data.updatedAt}>{time(data.updatedAt)}</time>
          </dd>
        </dl>
      )}
    </div>
  );
}

/**
 * React Flow node type `proof`; switches to the compact form when zoomed out. Memoised, and the
 * zoom subscription yields only a boolean, so pan and zoom re-render a node only when it crosses
 * `COMPACT_ZOOM` (UI §19.2; F-16.09). The detail level overrides the zoom: Overview is always
 * compact, Inspect never (F-15.08).
 */
export const ProofNode = memo(function ProofNode({
  id,
  data,
}: NodeProps<Node<FlowNodeData>>) {
  const zoomedOut = useStore((s) => s.transform[2] < COMPACT_ZOOM);
  const compact = compactNode(useDetailLevel(), zoomedOut);
  return (
    <>
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <ProofNodeCard id={id} data={data} compact={compact} />
      <Handle type="source" position={Position.Bottom} isConnectable={false} />
    </>
  );
});
