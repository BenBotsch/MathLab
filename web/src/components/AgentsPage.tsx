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
import { LoadError } from "./LoadError";
import { AgentComparison } from "./AgentComparison";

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
      <LoadError onRetry={state.retry}>
        Runs konnten nicht geladen werden.
      </LoadError>
    );
  const at = now();
  const profiles = runs.flatMap((r) => r.profiles);
  const queue = runs.flatMap((r) => r.queue);
  return (
    <section className="agents-page" aria-label="Agents">
      <h2>Agents</h2>
      {state.failedRuns.length > 0 && (
        <p role="alert">
          Events nicht geladen für: {state.failedRuns.join(", ")}
        </p>
      )}
      <section aria-label="Warteschlangen">
        <h3>Warteschlangen</h3>
        {queue.length === 0 ? (
          <p>Keine wartenden Aufträge.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Agent</th>
                <th>Auftrag</th>
                <th>Art</th>
                <th>Run</th>
                <th>Wartezeit</th>
              </tr>
            </thead>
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
          </table>
        )}
      </section>
      <AgentComparison entries={profiles} />
      {runs.map(({ runId, rows }) => (
        <section key={runId} aria-label={`Agenten von ${runId}`}>
          <h3>{runId}</h3>
          {rows.length === 0 ? (
            <p>Keine Agenten.</p>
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
        </section>
      ))}
    </section>
  );
}
