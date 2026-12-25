import { LEVEL_LABEL } from "../../hypothesis";
import type { Simulation } from "../../simulation";
import { EmptyState } from "../ui/EmptyState";

/** Hypotheses that came out of a simulation, each with its level. */
export function Hypotheses({ simulation: s }: { simulation: Simulation }) {
  return (
    <>
      <h4>Vermutungen</h4>
      {s.hypotheses.length === 0 ? (
        <EmptyState>Keine Vermutung aus dieser Simulation.</EmptyState>
      ) : (
        <ul>
          {s.hypotheses.map((h) => (
            <li key={h.id}>
              {h.statement} <strong>({LEVEL_LABEL[h.level]})</strong>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
