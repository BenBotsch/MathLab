import { useEffect, type Dispatch } from "react";
import { listRuns } from "../api";
import { AgentExplorer } from "./AgentExplorer";
import { HypothesisInspector } from "./HypothesisInspector";
import { LiveVisualization } from "./LiveVisualization";
import { MetricsDashboard } from "./MetricsDashboard";
import { NodeInspector } from "./NodeInspector";
import { ProofComparison } from "./ProofComparison";
import { ProofGraph } from "./ProofGraph";
import { RunHeader } from "./RunHeader";
import { EscalationTasks } from "./EscalationTasks";
import { StatusCards } from "./StatusCards";
import { Timeline } from "./Timeline";
import { Workspace } from "./Workspace";
import { ErrorBoundary } from "./ErrorBoundary";
import { DetailLevelSelect } from "./DetailLevelSelect";
import { DetailLevelContext } from "../detailLevel";
import { DETAIL_SECTION } from "../proofGraphMenu";
import { useClientStore, type ClientAction, type ViewState } from "../state";
import { errorText } from "../errorText";

/** "Active Runs": the run workspace with its four zones (F-15.03). */
export function ActiveRuns({
  fetchFn,
  openPage,
}: {
  fetchFn: typeof fetch;
  openPage: (page: string) => void;
}) {
  const { state, dispatch } = useClientStore();
  return (
    <DetailLevelContext.Provider value={state.view.detailLevel}>
      <Workspace
        controls={
          <DetailLevelSelect
            level={state.view.detailLevel}
            onChange={(level) => dispatch({ kind: "view/detail-level", level })}
          />
        }
        replayAt={state.replay.atSequence}
        agents={
          <ErrorBoundary
            resetKey={state.view.selectedRunId}
            label="Der Agent Explorer"
          >
            {state.view.selectedRunId === null ? (
              <Pending zone="Agent Explorer" />
            ) : (
              <AgentExplorer
                runId={state.view.selectedRunId}
                fetchFn={fetchFn}
                at={state.replay.atSequence}
                onSelectNode={(nodeId) =>
                  dispatch({ kind: "view/select-node", nodeId })
                }
              />
            )}
          </ErrorBoundary>
        }
        canvas={
          <ErrorBoundary
            resetKey={state.view.selectedRunId}
            label="Die Forschungsansicht"
          >
            <RunsPage
              fetchFn={fetchFn}
              view={state.view}
              at={state.replay.atSequence}
              dispatch={dispatch}
            />
          </ErrorBoundary>
        }
        inspector={
          <ErrorBoundary
            resetKey={`${state.view.selectedRunId}:${state.view.selectedNodeId}`}
            label="Der Detail Inspector"
          >
            <SelectionInspector
              onShowInKnowledgeGraph={() => openPage("knowledge-graph")}
              view={state.view}
              at={state.replay.atSequence}
              fetchFn={fetchFn}
              dispatch={dispatch}
            />
          </ErrorBoundary>
        }
        timeline={
          <ErrorBoundary
            resetKey={state.view.selectedRunId}
            label="Timeline & Console"
          >
            {state.view.selectedRunId === null ? (
              <Pending zone="Timeline & Console" />
            ) : (
              <Timeline
                runId={state.view.selectedRunId}
                fetchFn={fetchFn}
                at={state.replay.atSequence}
                selectedNodeId={state.view.selectedNodeId}
                onSelectNode={(nodeId) =>
                  dispatch({ kind: "view/select-node", nodeId })
                }
                onSeek={(sequence) =>
                  dispatch(
                    sequence === null
                      ? { kind: "replay/live" }
                      : { kind: "replay/seek", sequence },
                  )
                }
                onForked={(runId) => {
                  dispatch({ kind: "view/select-run", runId });
                }}
              />
            )}
          </ErrorBoundary>
        }
      />
    </DetailLevelContext.Provider>
  );
}

/** Placeholder of a workspace zone whose content comes with a later feature. */
function Pending({ zone }: { zone: string }) {
  return (
    <>
      <h3>{zone}</h3>
      <p className="placeholder">Noch nicht umgesetzt.</p>
    </>
  );
}

/**
 * Scroll the inspector section with this `aria-label` into view once it has rendered; the
 * inspector loads its sections after the selection, so a few frames are tried (F-16.07).
 */
function scrollToInspector(label: string, tries = 30) {
  const target = document.querySelector(
    `.selection-inspector [aria-label="${label}"]`,
  );
  if (target) target.scrollIntoView?.({ block: "start" });
  else if (tries > 0)
    requestAnimationFrame(() => scrollToInspector(label, tries - 1));
}

/**
 * Detail inspector zone: statement, Lean goal and method of the selected node (F-17.01). Further
 * inspector sections follow with the features of E17.
 */
function SelectionInspector({
  onShowInKnowledgeGraph,
  view,
  at,
  fetchFn,
  dispatch,
}: {
  onShowInKnowledgeGraph: () => void;
  view: ViewState;
  at: number | null;
  fetchFn: typeof fetch;
  dispatch: Dispatch<ClientAction>;
}) {
  return (
    <div className="selection-inspector">
      <h3>Detail Inspector</h3>
      {view.selectedNodeId === null ? (
        <p className="placeholder">Kein Knoten ausgewählt.</p>
      ) : (
        <>
          {view.selectedRunId !== null && (
            <NodeInspector
              runId={view.selectedRunId}
              nodeId={view.selectedNodeId}
              at={at}
              fetchFn={fetchFn}
              onSeek={(sequence) => dispatch({ kind: "replay/seek", sequence })}
            />
          )}
          <button
            type="button"
            className="panel-toggle"
            onClick={onShowInKnowledgeGraph}
          >
            Im Wissensgraph zeigen
          </button>
          <button
            type="button"
            className="panel-toggle"
            onClick={() => dispatch({ kind: "view/select-node", nodeId: null })}
          >
            Auswahl aufheben
          </button>
        </>
      )}
      {view.selectedRunId !== null && (
        <HypothesisInspector
          runId={view.selectedRunId}
          at={at}
          fetchFn={fetchFn}
        />
      )}
    </div>
  );
}

/** Active Runs: the run list from GET /runs (F-15.01); a selected run shows its header (F-15.04)
 * status cards (F-15.05) and its proof graph (F-16.01). Run list, selection and compared runs
 * live in the client store (F-15.15). */
function RunsPage({
  fetchFn,
  view,
  at,
  dispatch,
}: {
  fetchFn: typeof fetch;
  view: ViewState;
  at: number | null;
  dispatch: Dispatch<ClientAction>;
}) {
  const { state } = useClientStore();
  const { runList, runListError } = state.server;
  const selected = view.selectedRunId;
  const compared = view.comparedRunIds;

  useEffect(() => {
    let active = true;
    listRuns(fetchFn).then(
      (list) =>
        active && dispatch({ kind: "server/runs-loaded", runs: list.runs }),
      (err: unknown) => {
        const message = errorText(err);
        if (active) dispatch({ kind: "server/runs-failed", message });
      },
    );
    return () => {
      active = false;
    };
  }, [fetchFn, dispatch]);

  return (
    <>
      {selected && (
        <ErrorBoundary resetKey={selected} label="Die Run-Ansicht">
          <RunHeader runId={selected} fetchFn={fetchFn} replayAt={at} />
          <StatusCards runId={selected} fetchFn={fetchFn} />
          <MetricsDashboard runId={selected} fetchFn={fetchFn} />
          <EscalationTasks
            runId={selected}
            fetchFn={fetchFn}
            onSelectNode={(nodeId) =>
              dispatch({ kind: "view/select-node", nodeId })
            }
          />
          <ProofGraph
            runId={selected}
            fetchFn={fetchFn}
            at={at}
            selectedNodeId={view.selectedNodeId}
            onSelectNode={(nodeId) =>
              dispatch({ kind: "view/select-node", nodeId })
            }
            onOpenDetail={(nodeId, section) => {
              dispatch({ kind: "view/select-node", nodeId });
              scrollToInspector(DETAIL_SECTION[section].inspector);
            }}
          />
          <LiveVisualization runId={selected} fetchFn={fetchFn} at={at} />
        </ErrorBoundary>
      )}
      {compared.length >= 2 && (
        <ErrorBoundary resetKey={compared.join()} label="Der Beweisvergleich">
          <ProofComparison runIds={compared} fetchFn={fetchFn} />
        </ErrorBoundary>
      )}
      <h2>Runs</h2>
      {runListError !== null ? (
        <p role="alert">{runListError}</p>
      ) : runList === null ? (
        <p>Lade Runs …</p>
      ) : runList.length === 0 ? (
        <p>Keine Runs vorhanden.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th scope="col">Run</th>
              <th scope="col">Status</th>
              <th scope="col">Letzte Sequenz</th>
              <th scope="col">Vergleichen</th>
            </tr>
          </thead>
          <tbody>
            {runList.map((run) => (
              <tr key={run.run_id}>
                <td>
                  <button
                    type="button"
                    className="run-select"
                    aria-pressed={run.run_id === selected}
                    onClick={() =>
                      dispatch({ kind: "view/select-run", runId: run.run_id })
                    }
                  >
                    <code>{run.run_id}</code>
                  </button>
                </td>
                <td>{run.status}</td>
                <td>{run.last_sequence}</td>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Run ${run.run_id} vergleichen`}
                    checked={compared.includes(run.run_id)}
                    onChange={() =>
                      dispatch({
                        kind: "view/toggle-compared",
                        runId: run.run_id,
                      })
                    }
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
