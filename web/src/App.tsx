import { useEffect, useState, type Dispatch } from "react";
import { ApiRequestError, listRuns } from "./api";
import { AgentExplorer } from "./components/AgentExplorer";
import { AgentsPage } from "./components/AgentsPage";
import { Breadcrumbs } from "./components/Breadcrumbs";
import { CommandPalette } from "./components/CommandPalette";
import { ExperimentLaboratory } from "./components/ExperimentLaboratory";
import { HypothesisInspector } from "./components/HypothesisInspector";
import { GlobalNav } from "./components/GlobalNav";
import { KnowledgeGraph } from "./components/KnowledgeGraph";
import { KnowledgeLists } from "./components/KnowledgeLists";
import { LiveVisualization } from "./components/LiveVisualization";
import { MetricsDashboard } from "./components/MetricsDashboard";
import { NodeInspector } from "./components/NodeInspector";
import { ResearchOverview } from "./components/ResearchOverview";
import { ProofComparison } from "./components/ProofComparison";
import { ProblemExplorer } from "./components/ProblemExplorer";
import { ProofExplorer } from "./components/ProofExplorer";
import { ProofGraph } from "./components/ProofGraph";
import { RunHeader } from "./components/RunHeader";
import { EscalationTasks } from "./components/EscalationTasks";
import { SimulationWorkspace } from "./components/SimulationWorkspace";
import { StatusCards } from "./components/StatusCards";
import { SystemConfiguration } from "./components/SystemConfiguration";
import { Timeline } from "./components/Timeline";
import { ThemeSelect } from "./components/ThemeSelect";
import { Workspace } from "./components/Workspace";
import { DetailLevelSelect } from "./components/DetailLevelSelect";
import { DetailLevelContext } from "./detailLevel";
import { DEFAULT_PAGE, findEntry } from "./navigation";
import { DETAIL_SECTION } from "./proofGraphMenu";
import {
  ClientStateProvider,
  useClientStore,
  type ClientAction,
  type ViewState,
} from "./state";

/**
 * Research shell: a thin header, the global navigation and the workspace (F-15.01, F-15.02,
 * F-15.03, F-15.06). Only "Active Runs" is implemented; it loads the run list and shows it unchanged.
 * The selected run and proof node live in the view state of the shell, not in a view, so they
 * survive a change of view and every view marks the same node (F-16.06).
 */
export function App({ fetchFn = fetch }: { fetchFn?: typeof fetch }) {
  return (
    <ClientStateProvider>
      <Shell fetchFn={fetchFn} />
    </ClientStateProvider>
  );
}

function Shell({ fetchFn }: { fetchFn: typeof fetch }) {
  const [page, setPage] = useState(DEFAULT_PAGE);
  const { state, dispatch } = useClientStore();
  const entry = findEntry(page);
  return (
    <div className="shell">
      <header className="shell-header">
        <h1>MathLab</h1>
        <Breadcrumbs
          page={page}
          runId={state.view.selectedRunId}
          nodeId={state.view.selectedNodeId}
        />
        <ThemeSelect />
      </header>
      <CommandPalette
        runId={state.view.selectedRunId}
        fetchFn={fetchFn}
        onRun={(target) => {
          if (target.kind === "page") setPage(target.pageId);
          else {
            dispatch({ kind: "view/select-node", nodeId: target.nodeId });
            setPage(DEFAULT_PAGE);
          }
        }}
      />
      <div className="shell-body">
        <GlobalNav current={page} onSelect={setPage} />
        <main className="workspace">
          {page === "overview" ? (
            <ResearchOverview
              fetchFn={fetchFn}
              onOpenRun={(runId) => {
                dispatch({ kind: "view/select-run", runId });
                setPage(DEFAULT_PAGE);
              }}
            />
          ) : page === "experiments" ? (
            <ExperimentLaboratory fetchFn={fetchFn} />
          ) : page === "simulation" ? (
            <SimulationWorkspace
              fetchFn={fetchFn}
              initialRunId={state.view.selectedRunId}
              replayAt={state.replay.atSequence}
            />
          ) : page === "agents" ? (
            <AgentsPage fetchFn={fetchFn} />
          ) : page === "problems" ? (
            <ProblemExplorer
              fetchFn={fetchFn}
              onRunStarted={(runId) => {
                dispatch({ kind: "view/select-run", runId });
                setPage(DEFAULT_PAGE);
              }}
            />
          ) : page === "settings" ? (
            <SystemConfiguration fetchFn={fetchFn} />
          ) : page === "proof-explorer" ? (
            <ProofExplorer fetchFn={fetchFn} />
          ) : page === "theorems" || page === "methods" ? (
            <KnowledgeLists key={page} kind={page} fetchFn={fetchFn} />
          ) : page === "knowledge-graph" ? (
            <KnowledgeGraph
              fetchFn={fetchFn}
              selectedId={state.view.selectedNodeId}
              onSelect={(nodeId) =>
                dispatch({ kind: "view/select-node", nodeId })
              }
              onOpenInProofGraph={(lemma) => {
                // The lemma's source is its run and its ID is the proof node's ID (F-10.03).
                dispatch({ kind: "view/select-run", runId: lemma.source_id });
                dispatch({ kind: "view/select-node", nodeId: lemma.object_id });
                setPage(DEFAULT_PAGE);
              }}
            />
          ) : entry?.implemented ? (
            <DetailLevelContext.Provider value={state.view.detailLevel}>
              <Workspace
                controls={
                  <DetailLevelSelect
                    level={state.view.detailLevel}
                    onChange={(level) =>
                      dispatch({ kind: "view/detail-level", level })
                    }
                  />
                }
                replayAt={state.replay.atSequence}
                agents={
                  state.view.selectedRunId === null ? (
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
                  )
                }
                canvas={
                  <RunsPage
                    fetchFn={fetchFn}
                    view={state.view}
                    at={state.replay.atSequence}
                    dispatch={dispatch}
                  />
                }
                inspector={
                  <SelectionInspector
                    onShowInKnowledgeGraph={() => setPage("knowledge-graph")}
                    view={state.view}
                    at={state.replay.atSequence}
                    fetchFn={fetchFn}
                    dispatch={dispatch}
                  />
                }
                timeline={
                  state.view.selectedRunId === null ? (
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
                  )
                }
              />
            </DetailLevelContext.Provider>
          ) : (
            <>
              <h2>{entry?.label}</h2>
              <p className="placeholder">
                Diese Ansicht ist noch nicht umgesetzt.
              </p>
            </>
          )}
        </main>
      </div>
    </div>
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
        const message =
          err instanceof ApiRequestError
            ? `${err.error}: ${err.message}`
            : "Backend nicht erreichbar";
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
        <>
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
        </>
      )}
      {compared.length >= 2 && (
        <ProofComparison runIds={compared} fetchFn={fetchFn} />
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
