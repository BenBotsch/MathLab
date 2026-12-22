import { useMemo, useState } from "react";
import type { EventEnvelope } from "../api";
import {
  AGENT_STATUS_LABEL,
  agentTree,
  foldAgents,
  type AgentExecution,
  type AgentStatus,
} from "../agents";
import { eventsUntil } from "../replay";
import { useRunEvents } from "../useRunEvents";
import { AgentActions } from "./AgentActions";
import { AgentCard } from "./AgentCard";
import { AgentExecutionGraph } from "./AgentExecutionGraph";
import { AgentInspector } from "./AgentInspector";
import { AgentTraceSpans } from "./AgentTraceSpans";
import { AgentUsageTable } from "./AgentUsageTable";
import { VirtualList } from "./VirtualList";
import { Button } from "./ui/Button";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

/** Row height of the agent list in pixels (geometry of the virtual list). */
const ROW_HEIGHT = 56;

const AGENT_STATUS_ROLE: Record<AgentStatus, string> = {
  RUNNING: "primary",
  FINISHED: "success",
  FAILED: "danger",
  PAUSED: "warning",
  CANCELLED: "neutral",
};

function AgentRow({
  execution,
  depth,
  selected,
  onSelect,
}: {
  execution: AgentExecution;
  depth: number;
  selected: boolean;
  onSelect: (executionId: string) => void;
}) {
  const failed = execution.status === "FAILED";
  return (
    <div
      className="agent-row"
      data-status={execution.status}
      data-execution={execution.executionId}
    >
      {Array.from({ length: depth }, (_, i) => (
        <span key={i} className="agent-indent" aria-hidden="true" />
      ))}
      <div className="agent-body">
        <div className="agent-head">
          <Button
            className="agent-select"
            aria-pressed={selected}
            onClick={() => onSelect(execution.executionId)}
          >
            {execution.agentId}
          </Button>
          <span
            className="status-badge"
            data-role={AGENT_STATUS_ROLE[execution.status]}
          >
            {AGENT_STATUS_LABEL[execution.status]}
          </span>
        </div>
        <div className="agent-task">
          {execution.taskId ? (
            <>
              Aufgabe <code>{execution.taskId}</code>
            </>
          ) : (
            "Keine Aufgabe"
          )}
          {failed && execution.reason && (
            <ErrorState inline className="agent-error">
              {" "}
              {execution.reason}
            </ErrorState>
          )}
        </div>
        {execution.lastActivity && (
          <div className="agent-activity" title={execution.lastActivity.text}>
            {failed ? "Letzte bekannte Aktivität: " : "Zuletzt: "}
            {execution.lastActivity.text}
          </div>
        )}
      </div>
    </div>
  );
}

/** Agents of the given events in their task hierarchy (UI §3.1 Agent Explorer). */
export function AgentExplorerView({
  events,
  runId,
  traceRunId,
  onSelectNode,
  fetchFn = fetch,
}: {
  events: readonly EventEnvelope[];
  /** Set in live mode only: the card then offers the agent actions of F-18.06. */
  runId?: string | undefined;
  /** Run whose span archive the card reads; with `onSelectNode` it shows the spans (F-18.05). */
  traceRunId?: string | undefined;
  /** Opens a proof node in the inspector. */
  onSelectNode?: ((nodeId: string) => void) | undefined;
  fetchFn?: typeof fetch;
}) {
  const rows = useMemo(() => agentTree(foldAgents(events)), [events]);
  const [selected, setSelected] = useState<string | null>(null);
  if (rows.length === 0)
    return <EmptyState>Noch keine Agenten gestartet.</EmptyState>;
  const card = rows.find((r) => r.execution.executionId === selected);
  return (
    <>
      <VirtualList
        items={rows}
        rowHeight={ROW_HEIGHT}
        label="Agenten"
        itemKey={(row) => row.execution.executionId}
        renderRow={(row) => (
          <AgentRow
            execution={row.execution}
            depth={row.depth}
            selected={row.execution.executionId === selected}
            onSelect={(id) => setSelected(id === selected ? null : id)}
          />
        )}
      />
      {card && (
        <>
          <AgentCard execution={card.execution} />
          {runId !== undefined && (
            <AgentActions
              runId={runId}
              execution={card.execution}
              fetchFn={fetchFn}
            />
          )}
          <AgentInspector
            events={events}
            executionId={card.execution.executionId}
          />
          {traceRunId !== undefined && onSelectNode !== undefined && (
            <AgentTraceSpans
              runId={traceRunId}
              executionId={card.execution.executionId}
              events={events}
              onSelectNode={onSelectNode}
              fetchFn={fetchFn}
            />
          )}
        </>
      )}
      <AgentUsageTable events={events} />
    </>
  );
}

/** Agent list of a run, live from the event stream (F-18.01), or at replay sequence `at`. */
export function AgentExplorer({
  runId,
  fetchFn = fetch,
  retryMs,
  at = null,
  onSelectNode,
}: {
  runId: string;
  fetchFn?: typeof fetch;
  retryMs?: number;
  at?: number | null;
  /** Opens a proof node in the inspector, e.g. from a span (F-18.05). */
  onSelectNode?: ((nodeId: string) => void) | undefined;
}) {
  const state = useRunEvents(runId, fetchFn, retryMs);
  return (
    <Panel
      className="agent-explorer"
      label="Agentenliste"
      title="Agenten"
      level={3}
    >
      {state.kind === "loading" && <p>Lade Agenten …</p>}
      {state.kind === "failed" && <ErrorState>Agenten nicht ladbar</ErrorState>}
      {state.kind === "loaded" && (
        <AgentExplorerView
          events={eventsUntil(state.events, at)}
          runId={at === null ? runId : undefined}
          traceRunId={runId}
          onSelectNode={onSelectNode}
          fetchFn={fetchFn}
        />
      )}
      {state.kind === "loaded" && at === null && (
        <AgentExecutionGraph
          runId={runId}
          version={state.events.length}
          fetchFn={fetchFn}
        />
      )}
    </Panel>
  );
}
