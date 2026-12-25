import { MARK_LABEL } from "../SimulationPlot";

const LEGEND = [
  ["plot-mark", "critical", "M8 0V16", MARK_LABEL.critical],
  ["plot-mark", "sign-change", "M8 0V16", MARK_LABEL["sign-change"]],
  ["plot-mark", "discontinuity", "M8 0V16", MARK_LABEL.discontinuity],
  ["plot-extreme", undefined, "M2 13h12l-6 -10z", "Maximum"],
  ["plot-extreme", undefined, "M2 3h12l-6 10z", "Minimum"],
  ["plot-violation", undefined, "M4 4l8 8m0 -8l-8 8", "Verletzt Behauptung"],
  ["plot-undefined", undefined, "M8 16v-8", "Nicht endlich"],
] as const;

export function Legend() {
  return (
    <ul className="simulation-legend" aria-label="Legende">
      {LEGEND.map(([className, mark, d, label]) => (
        <li key={label}>
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path className={className} data-mark={mark} d={d} />
          </svg>
          {label}
        </li>
      ))}
    </ul>
  );
}
