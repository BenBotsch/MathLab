import { Suspense, useEffect, type Dispatch } from "react";
import { listRuns } from "../api";
import { AgentExplorer } from "./AgentExplorer";
import { HypothesisInspector } from "./HypothesisInspector";
import { LiveVisualization } from "./LiveVisualization";
import { MetricsDashboard } from "./MetricsDashboard";
import { NodeInspector } from "./NodeInspector";
import { ProofComparison } from "./ProofComparison";
import { RunHeader } from "./RunHeader";
import { RunTable } from "./RunTable";
import { Tabs } from "./Tabs";
import { RUN_TABS } from "../runTabs";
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
import { lazyView } from "../lazyView";
import { useLoad } from "../useLoad";
import { Button } from "./ui/Button";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";

// The graph library is large and only this tab needs it (F-26.23).
const ProofGraph = lazyView(() =>
  import("./ProofGraph").then((m) => m.ProofGraph),
);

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
      <EmptyState>Noch nicht umgesetzt.</EmptyState>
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
        <EmptyState>Kein Knoten ausgewählt.</EmptyState>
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
          <Button className="panel-toggle" onClick={onShowInKnowledgeGraph}>
            Im Wissensgraph zeigen
          </Button>
          <Button
            className="panel-toggle"
            onClick={() => dispatch({ kind: "view/select-node", nodeId: null })}
          >
            Auswahl aufheben
          </Button>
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

  const { data, error, reload } = useLoad(listRuns, fetchFn, "");
  // The list lives in the client store (F-15.15), so the answer is handed on.
  useEffect(() => {
    if (data !== undefined)
      dispatch({ kind: "server/runs-loaded", runs: data.runs });
  }, [data, dispatch]);
  useEffect(() => {
    if (error !== undefined)
      dispatch({ kind: "server/runs-failed", message: errorText(error) });
  }, [error, dispatch]);

  return (
    <>
      {selected && (
        <ErrorBoundary resetKey={selected} label="Die Run-Ansicht">
          <RunHeader runId={selected} fetchFn={fetchFn} replayAt={at} />
          <EscalationTasks
            runId={selected}
            fetchFn={fetchFn}
            onSelectNode={(nodeId) => {
              dispatch({ kind: "view/select-node", nodeId });
              // "Show" means in the graph.
              dispatch({ kind: "view/run-tab", tab: "graph" });
            }}
          />
          <Tabs
            key={selected}
            label="Run-Ansicht"
            idPrefix="run"
            tabs={RUN_TABS}
            selected={view.runTab}
            onSelect={(tab) => dispatch({ kind: "view/run-tab", tab })}
            panels={{
              overview: (
                <>
                  <StatusCards runId={selected} fetchFn={fetchFn} />
                  <LiveVisualization
                    runId={selected}
                    fetchFn={fetchFn}
                    at={at}
                  />
                </>
              ),
              graph: (
                // Without its code the header and the other tabs stay usable.
                <ErrorBoundary label="Der Beweisgraph">
                  <Suspense fallback={<p role="status">Lade Beweisgraph …</p>}>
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
                  </Suspense>
                </ErrorBoundary>
              ),
              metrics: <MetricsDashboard runId={selected} fetchFn={fetchFn} />,
            }}
          />
        </ErrorBoundary>
      )}
      {compared.length >= 2 && (
        <ErrorBoundary resetKey={compared.join()} label="Der Beweisvergleich">
          <ProofComparison runIds={compared} fetchFn={fetchFn} />
        </ErrorBoundary>
      )}
      <h2>Runs</h2>
      {runListError !== null ? (
        <ErrorState onRetry={reload}>{runListError}</ErrorState>
      ) : runList === null ? (
        <p>Lade Runs …</p>
      ) : runList.length === 0 ? (
        <EmptyState>Keine Runs vorhanden.</EmptyState>
      ) : (
        <RunTable
          runs={runList}
          selected={selected}
          compared={compared}
          onSelect={(runId) => dispatch({ kind: "view/select-run", runId })}
          onToggleCompared={(runId) =>
            dispatch({ kind: "view/toggle-compared", runId })
          }
        />
      )}
    </>
  );
}
