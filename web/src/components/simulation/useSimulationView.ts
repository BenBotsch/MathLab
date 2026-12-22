import { useState } from "react";
import {
  measuresOf,
  parametersOf,
  type Measure,
  type Simulation,
} from "../../simulation";

/** Simulations shown at first; the others can be switched on. */
const SHOWN = 4;

/** Which simulations are shown and along which parameters and measure they are plotted. */
export function useSimulationView(
  simulations: readonly Simulation[],
  followedRuns: number,
) {
  const [toggled, setToggled] = useState<Readonly<Record<string, boolean>>>({});
  const [xChoice, setXChoice] = useState<string | null>(null);
  const [yChoice, setYChoice] = useState<string | null>(null);
  const [measureChoice, setMeasureChoice] = useState<Measure>("value");

  // Each run starts with its first simulations, so a second run is visible at once.
  // A changed version is shown next to the simulation it derives from (F-20.18).
  const byId = new Map(simulations.map((s) => [s.id, s]));
  const byDefault = (s: Simulation, depth = 0): boolean => {
    const origin = s.derivedFrom === null ? undefined : byId.get(s.derivedFrom);
    return (
      simulations.filter((o) => o.runId === s.runId).indexOf(s) <
        SHOWN / followedRuns ||
      (origin !== undefined && depth < simulations.length
        ? byDefault(origin, depth + 1)
        : false)
    );
  };
  const isShown = (s: Simulation) => toggled[s.id] ?? byDefault(s);
  const shown = simulations.filter(isShown);
  const names = parametersOf(shown);
  const x = xChoice !== null && names.includes(xChoice) ? xChoice : names[0];
  const others = names.filter((n) => n !== x);
  // Two varied parameters form a surface unless the user chose otherwise.
  const y =
    yChoice !== null && (yChoice === "" || others.includes(yChoice))
      ? yChoice
      : (others[0] ?? "");
  const measures = measuresOf(shown);
  const measure = measures.includes(measureChoice) ? measureChoice : "value";
  const toggle = (id: string, on: boolean) =>
    setToggled({ ...toggled, [id]: on });
  return {
    isShown,
    toggle,
    shown,
    names,
    x,
    others,
    y,
    measures,
    measure,
    setXChoice,
    setYChoice,
    setMeasureChoice,
  };
}

export type SimulationView = ReturnType<typeof useSimulationView>;
