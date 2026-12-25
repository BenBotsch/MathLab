import { ErrorState } from "./ui/ErrorState";
import { EmptyState } from "./ui/EmptyState";
import { Panel } from "./ui/Panel";
import { FormalEvidence } from "./simulation/FormalEvidence";
import { NumericsSection } from "./simulation/NumericsSection";
import { RunFeed } from "./simulation/RunFeed";
import { SimulationControls } from "./simulation/SimulationControls";
import { SymbolicEvidence } from "./simulation/SymbolicEvidence";
import { useRunSelection } from "./simulation/useRunSelection";
import { useSimulationView } from "./simulation/useSimulationView";

/**
 * Simulation workspace (UI §11.2, §11.3; F-21.04): follows one run live, optionally next to a
 * second one, and shows its simulations as plots with settings and findings. Numerical, symbolic
 * and formal results stay in separate sections because they come from separate events.
 */
export function SimulationWorkspace({
  fetchFn = fetch,
  initialRunId = null,
  replayAt = null,
  onSelectRun,
}: {
  fetchFn?: typeof fetch;
  initialRunId?: string | null;
  /** Tells the shell which run was picked, so the URL names it. */
  onSelectRun?: (runId: string) => void;
  /** Set in replay: a historical state is read-only, so no parameter can be changed (UI §9.3). */
  replayAt?: number | null;
}) {
  const {
    runList,
    runs,
    statuses,
    runId,
    setChosenRun,
    setOtherRun,
    onChange,
    followed,
    simulations,
    calculations,
    failed,
    loading,
  } = useRunSelection(fetchFn, initialRunId);
  const view = useSimulationView(simulations, followed.length);

  if (runList.error !== undefined)
    return (
      <ErrorState onRetry={runList.reload}>
        Runs konnten nicht geladen werden.
      </ErrorState>
    );
  if (runs === undefined) return <p role="status">Runs laden …</p>;

  return (
    <Panel label="Simulation Workspace" title="Simulation" level={2}>
      <p className="placeholder">
        Simulationen sind Evidenz und kein Beweis. Die Plots zeigen eine Auswahl
        der ausgewerteten Punkte, die Befunde beziehen sich auf alle.
      </p>
      {followed.map((id) => (
        <RunFeed key={id} runId={id} fetchFn={fetchFn} onChange={onChange} />
      ))}
      {runId === undefined ? (
        <EmptyState>Keine Runs vorhanden.</EmptyState>
      ) : (
        <>
          <SimulationControls
            runs={runs}
            runId={runId}
            otherRun={followed[1] ?? ""}
            view={view}
            onSelectRun={(id) => {
              setChosenRun(id);
              onSelectRun?.(id);
            }}
            onCompare={setOtherRun}
          />
          {failed.length > 0 && (
            <ErrorState>
              Events nicht geladen für: {failed.join(", ")}
            </ErrorState>
          )}
          {loading && <p role="status">Events laden …</p>}
          <NumericsSection
            simulations={simulations}
            view={view}
            statuses={statuses}
            withRun={followed.length > 1}
            loading={loading}
            replayAt={replayAt}
            fetchFn={fetchFn}
          />
          <SymbolicEvidence calculations={calculations} />
          <FormalEvidence calculations={calculations} />
        </>
      )}
    </Panel>
  );
}
