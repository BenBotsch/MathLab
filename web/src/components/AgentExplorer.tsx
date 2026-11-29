import { useMemo } from "react";
import type { EventEnvelope } from "../api";
import {
  agentTree,
  foldAgents,
  type AgentExecution,
  type AgentStatus,
} from "../agents";
import { useRunEvents } from "../useRunEvents";
import { VirtualList } from "./VirtualList";

/** Row height of the agent list in pixels (geometry of the virtual list). */
const ROW_HEIGHT = 56;

export const AGENT_STATUS_LABEL: Record<AgentStatus, string> = {
  RUNNING: "Aktiv",
  FINISHED: "Beendet",
  FAILED: "Fehler",
  PAUSED: "Pausiert",
  CANCELLED: "Abgebrochen",
};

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
}: {
  execution: AgentExecution;
  depth: number;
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
          <strong>{execution.agentId}</strong>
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
            <span className="agent-error" role="alert">
              {" "}
              {execution.reason}
            </span>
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
}: {
  events: readonly EventEnvelope[];
}) {
  const rows = useMemo(() => agentTree(foldAgents(events)), [events]);
  if (rows.length === 0)
    return <p className="placeholder">Noch keine Agenten gestartet.</p>;
  return (
    <VirtualList
      items={rows}
      rowHeight={ROW_HEIGHT}
      label="Agenten"
      itemKey={(row) => row.execution.executionId}
      renderRow={(row) => (
        <AgentRow execution={row.execution} depth={row.depth} />
      )}
    />
  );
}

/** Agent list of a run, live from the event stream (F-18.01). */
export function AgentExplorer({
  runId,
  fetchFn = fetch,
  retryMs,
}: {
  runId: string;
  fetchFn?: typeof fetch;
  retryMs?: number;
}) {
  const state = useRunEvents(runId, fetchFn, retryMs);
  return (
    <section className="agent-explorer" aria-label="Agentenliste">
      <h3>Agenten</h3>
      {state.kind === "loading" && <p>Lade Agenten …</p>}
      {state.kind === "failed" && <p role="alert">Agenten nicht ladbar</p>}
      {state.kind === "loaded" && <AgentExplorerView events={state.events} />}
    </section>
  );
}
