import {
  Handle,
  Position,
  useStore,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import type { FlowNodeData, GraphNodeKind } from "../proofGraph";
import { NodeStatusBadge } from "./NodeStatusBadge";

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

/** Content of a proof node; `compact` is the zoomed-out form with title, kind and status. */
export function ProofNodeCard({
  data,
  compact,
}: {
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
              <dd>{data.priority}</dd>
            </>
          )}
          {data.estimate !== null && (
            <>
              <dt>Lösbarkeit (Schätzung)</dt>
              <dd>ca. {Math.round(data.estimate * 100)} %</dd>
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

/** React Flow node type `proof`; switches to the compact form when zoomed out. */
export function ProofNode({ data }: NodeProps<Node<FlowNodeData>>) {
  const compact = useStore((s) => s.transform[2] < COMPACT_ZOOM);
  return (
    <>
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <ProofNodeCard data={data} compact={compact} />
      <Handle type="source" position={Position.Bottom} isConnectable={false} />
    </>
  );
}
