import type { RunStatus } from "../../api";
import { comparisonKey, type Simulation } from "../../simulation";
import { EmptyState } from "../ui/EmptyState";
import { Panel } from "../ui/Panel";
import { Legend } from "./Legend";
import { SimulationCard } from "./SimulationCard";
import { SimulationChoice } from "./SimulationChoice";
import type { SimulationView } from "./useSimulationView";

/** Runs in which a command still takes effect (Control API: running or paused). */
const CHANGEABLE: readonly RunStatus[] = ["RUNNING", "PAUSED"];

/** The numerical results: choice, legend and one card per shown simulation. */
export function NumericsSection({
  simulations,
  view,
  statuses,
  withRun,
  loading,
  replayAt,
  fetchFn,
}: {
  simulations: readonly Simulation[];
  view: SimulationView;
  statuses: Readonly<Record<string, RunStatus>>;
  withRun: boolean;
  loading: boolean;
  replayAt: number | null;
  fetchFn: typeof fetch;
}) {
  const { shown } = view;
  return (
    <Panel label="Numerik" level={3}>
      <p className="inspector-source">
        Events <code>simulation.run.completed</code> und{" "}
        <code>simulation.sample.received</code>
      </p>
      {simulations.length === 0 ? (
        !loading && <EmptyState>Keine Simulationen vorhanden.</EmptyState>
      ) : (
        <>
          {simulations.length > 1 && (
            <SimulationChoice
              simulations={simulations}
              withRun={withRun}
              isShown={view.isShown}
              onToggle={view.toggle}
            />
          )}
          <Legend />
          <div className="simulation-grid">
            {shown.map((s) => (
              <SimulationCard
                key={s.id}
                simulation={s}
                peers={shown.filter(
                  (p) => comparisonKey(p) === comparisonKey(s),
                )}
                xChoice={view.x}
                yChoice={view.y}
                measureChoice={view.measure}
                canChange={
                  replayAt === null &&
                  s.single &&
                  s.settings !== null &&
                  CHANGEABLE.includes(statuses[s.runId] ?? "COMPLETED")
                }
                fetchFn={fetchFn}
              />
            ))}
          </div>
        </>
      )}
    </Panel>
  );
}
