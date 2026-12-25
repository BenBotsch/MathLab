import type { Measure } from "../../simulation";
import { MEASURE_LABEL } from "../SimulationPlot";
import { Select } from "./Select";
import type { SimulationView } from "./useSimulationView";

/** Choice of the runs, the parameters and the plotted measure. */
export function SimulationControls({
  runs,
  runId,
  otherRun,
  view,
  onSelectRun,
  onCompare,
}: {
  runs: readonly string[];
  runId: string;
  /** The compared run, or "" for none. */
  otherRun: string;
  view: SimulationView;
  onSelectRun: (runId: string) => void;
  onCompare: (runId: string) => void;
}) {
  const { x, y, others, names, measure, measures } = view;
  return (
    <div className="simulation-controls">
      <Select
        label="Run"
        value={runId}
        options={runs.map((id) => [id, id])}
        onChange={onSelectRun}
      />
      <Select
        label="Vergleichen mit"
        value={otherRun}
        options={[
          ["", "keinem Run"],
          ...runs.filter((id) => id !== runId).map((id) => [id, id] as const),
        ]}
        onChange={onCompare}
      />
      {x !== undefined && (
        <>
          <Select
            label="Parameter"
            value={x}
            options={names.map((n) => [n, n])}
            onChange={view.setXChoice}
          />
          {others.length > 0 && (
            <Select
              label="Zweiter Parameter"
              value={y}
              options={[["", "keiner"], ...others.map((n) => [n, n] as const)]}
              onChange={view.setYChoice}
            />
          )}
          <Select
            label="Größe"
            value={measure}
            options={measures.map((m) => [m, MEASURE_LABEL[m]])}
            onChange={(m) => view.setMeasureChoice(m as Measure)}
          />
        </>
      )}
    </div>
  );
}
