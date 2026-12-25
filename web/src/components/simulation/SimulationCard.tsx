import {
  extent,
  measured,
  measuresOf,
  parametersOf,
  type Extent,
  type Measure,
  type Simulation,
} from "../../simulation";
import { ExperimentChange } from "../ExperimentChange";
import { SimulationPlot } from "../SimulationPlot";
import { EmptyState } from "../ui/EmptyState";
import { Findings } from "./Findings";
import { nameOf } from "./names";
import { SampleTable } from "./SampleTable";
import { Settings } from "./Settings";

export function SimulationCard({
  simulation: s,
  peers,
  xChoice,
  yChoice,
  measureChoice,
  canChange,
  fetchFn,
}: {
  simulation: Simulation;
  /** Shown simulations with the same experiment and parameters, including this one. */
  peers: readonly Simulation[];
  xChoice: string | undefined;
  yChoice: string;
  measureChoice: Measure;
  /** The run is live and this simulation can be changed (F-20.18). */
  canChange: boolean;
  fetchFn: typeof fetch;
}) {
  // A choice this simulation has no data for falls back to its own parameter or the value.
  const names = parametersOf([s]);
  const xName =
    xChoice !== undefined && names.includes(xChoice) ? xChoice : names[0];
  const yName = yChoice !== xName && names.includes(yChoice) ? yChoice : null;
  const measure = measuresOf([s]).includes(measureChoice)
    ? measureChoice
    : "value";
  const rows = peers.flatMap((p) => [
    ...p.samples,
    ...(measure === "value"
      ? [p.minimum, p.maximum].filter((e) => e !== null)
      : []),
  ]);
  const along = (name: string): Extent | null =>
    extent(rows.flatMap((r) => r.point[name] ?? []));
  const values = extent(rows.flatMap((r) => measured(r, measure)));
  const xExtent = xName === undefined ? null : along(xName);
  const yExtent = yName === null ? values : along(yName);
  return (
    <article className="symbolic-calculation" aria-label={nameOf(s)}>
      <h3>
        {nameOf(s)}{" "}
        <span className="status-badge" data-role="primary">
          <span aria-hidden="true">≈</span>
          <span>Experimentell</span>
        </span>
      </h3>
      <p className="inspector-source">
        Run <code>{s.runId}</code> · Simulation <code>{s.id}</code>
        {s.derivedFrom !== null && (
          <>
            {" "}
            · Version {s.version ?? "?"}, abgeleitet von{" "}
            <code>{s.derivedFrom}</code>
          </>
        )}
      </p>
      {xName !== undefined && xExtent && yExtent && values ? (
        <SimulationPlot
          simulation={s}
          xName={xName}
          yName={yName}
          measure={measure}
          xExtent={xExtent}
          yExtent={yExtent}
          valueExtent={values}
        />
      ) : (
        <EmptyState>Keine darstellbaren Stichproben.</EmptyState>
      )}
      <Settings simulation={s} />
      <Findings simulation={s} />
      <SampleTable simulation={s} measure={measure} />
      {canChange && <ExperimentChange simulation={s} fetchFn={fetchFn} />}
    </article>
  );
}
