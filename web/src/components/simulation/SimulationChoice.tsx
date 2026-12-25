import type { Simulation } from "../../simulation";
import { Field } from "../ui/Field";
import { nameOf } from "./names";

/** Check boxes that switch single simulations on and off. */
export function SimulationChoice({
  simulations,
  withRun,
  isShown,
  onToggle,
}: {
  simulations: readonly Simulation[];
  /** Two runs are followed, so each entry names its run. */
  withRun: boolean;
  isShown: (s: Simulation) => boolean;
  onToggle: (id: string, on: boolean) => void;
}) {
  return (
    <fieldset className="simulation-choice">
      <legend>Angezeigte Simulationen</legend>
      {simulations.map((s, i) => (
        <Field
          key={s.id}
          label={
            <>
              {" "}
              {i + 1}. {nameOf(s)}
              {withRun && ` (${s.runId})`}
            </>
          }
          controlFirst
        >
          <input
            type="checkbox"
            checked={isShown(s)}
            onChange={(e) => onToggle(s.id, e.target.checked)}
          />
        </Field>
      ))}
      <p className="inspector-source">
        Simulationen mit gleichem Experiment und gleichen Parametern haben
        gleiche Achsen.
      </p>
    </fieldset>
  );
}
