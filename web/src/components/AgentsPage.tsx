import { useEffect, useState } from "react";
import { listRuns } from "../api";
import {
  AGENT_STATUS_LABEL,
  agentTree,
  foldAgents,
  queuedTasks,
  waitSeconds,
  type AgentRow,
  type QueuedTask,
} from "../agents";
import { loadProjection } from "../state";

interface RunAgents {
  readonly runId: string;
  readonly rows: readonly AgentRow[];
}

type Loaded =
  | { kind: "loading" }
  | { kind: "failed" }
  | {
      kind: "loaded";
      runs: readonly RunAgents[];
      queue: readonly QueuedTask[];
      failedRuns: readonly string[];
    };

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
  const [state, setState] = useState<Loaded>({ kind: "loading" });
  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const { runs } = await listRuns(fetchFn);
        const results = await Promise.all(
          runs.map(async ({ run_id }) => {
            try {
              const { events } = await loadProjection(run_id, fetchFn);
              return { runId: run_id, events };
            } catch {
              return { runId: run_id, events: null };
            }
          }),
        );
        if (!active) return;
        setState({
          kind: "loaded",
          runs: results.flatMap(({ runId, events }) =>
            events === null
              ? []
              : [{ runId, rows: agentTree(foldAgents(events)) }],
          ),
          queue: results.flatMap(({ events }) =>
            events === null ? [] : queuedTasks(events),
          ),
          failedRuns: results
            .filter(({ events }) => events === null)
            .map(({ runId }) => runId),
        });
      } catch {
        if (active) setState({ kind: "failed" });
      }
    })();
    return () => {
      active = false;
    };
  }, [fetchFn]);

  if (state.kind === "loading") return <p role="status">Agenten laden …</p>;
  if (state.kind === "failed")
    return <p role="alert">Runs konnten nicht geladen werden.</p>;
  const at = now();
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
        {state.queue.length === 0 ? (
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
              {[...state.queue]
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
      {state.runs.map(({ runId, rows }) => (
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
