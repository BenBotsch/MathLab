import { useMemo } from "react";
import {
  AGENT_STATUS_LABEL,
  agentTree,
  foldAgents,
  queuedTasks,
  waitSeconds,
} from "../agents";
import { profileEntries } from "../agentComparison";
import { useAllRuns } from "../allRuns";
import { AgentComparison } from "./AgentComparison";
import { DataTable } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

/**
 * Agent Explorer page across runs (UI §2.1, §2.2; ARCH §14.1; F-18.07): the agent hierarchy of
 * every run with task, model and tool calls, and the queue of tasks that wait for an agent with
 * their wait time. A run whose events fail to load is named, the other runs stay visible.
 */
export function AgentsPage({
  fetchFn = fetch,
  now = Date.now,
}: {
  fetchFn?: typeof fetch;
  now?: () => number;
}) {
  const state = useAllRuns(fetchFn);
  const runs = useMemo(
    () =>
      state.kind === "loaded"
        ? state.runs.map(({ runId, events }) => ({
            runId,
            rows: agentTree(foldAgents(events)),
            queue: queuedTasks(events),
            profiles: profileEntries(runId, events),
          }))
        : [],
    [state],
  );
  if (state.kind === "loading") return <p role="status">Agenten laden …</p>;
  if (state.kind === "failed")
    return (
      <ErrorState onRetry={state.retry}>
        Runs konnten nicht geladen werden.
      </ErrorState>
    );
  const at = now();
  const profiles = runs.flatMap((r) => r.profiles);
  const queue = runs.flatMap((r) => r.queue);
  return (
    <Panel className="agents-page" label="Agents" level={2}>
      {state.failedRuns.length > 0 && (
        <ErrorState>
          Events nicht geladen für: {state.failedRuns.join(", ")}
        </ErrorState>
      )}
      <Panel label="Warteschlangen" level={3}>
        {queue.length === 0 ? (
          <EmptyState>Keine wartenden Aufträge.</EmptyState>
        ) : (
          <DataTable columns={["Agent", "Auftrag", "Art", "Run", "Wartezeit"]}>
            <tbody>
              {[...queue]
                .sort((a, b) => a.requestedAt.localeCompare(b.requestedAt))
                .map((task) => {
                  const wait = waitSeconds(task, at);
                  return (
                    <tr
                      key={`${task.runId}/${task.taskId}`}
                      data-task={task.taskId}
                    >
                      <td>{task.agentId}</td>
                      <td>{task.taskId}</td>
                      <td>{task.request}</td>
                      <td>{task.runId}</td>
                      <td>{wait === null ? "unbekannt" : `${wait} s`}</td>
                    </tr>
                  );
                })}
            </tbody>
          </DataTable>
        )}
      </Panel>
      <AgentComparison entries={profiles} />
      {runs.map(({ runId, rows }) => (
        <Panel
          key={runId}
          label={`Agenten von ${runId}`}
          title={<>{runId}</>}
          level={3}
        >
          {rows.length === 0 ? (
            <EmptyState>Keine Agenten.</EmptyState>
          ) : (
            <ul className="agents-page-list">
              {rows.map(({ execution: e, depth }) => (
                <li
                  key={e.executionId}
                  data-execution={e.executionId}
                  className="agent-row"
                >
                  {Array.from({ length: depth }, (_, i) => (
                    <span key={i} className="agent-indent" aria-hidden="true" />
                  ))}
                  <strong>{e.agentId}</strong>{" "}
                  <span className="badge">{AGENT_STATUS_LABEL[e.status]}</span>{" "}
                  Auftrag {e.taskId ?? "–"} · Modell{" "}
                  {e.model ?? "nicht erfasst"} · Tools {e.toolCalls}
                  {e.lastToolCall ? ` (zuletzt ${e.lastToolCall.tool})` : ""}
                </li>
              ))}
            </ul>
          )}
        </Panel>
      ))}
    </Panel>
  );
}
