import type { Simulation } from "../../simulation";
import { sampleText, MARK_LABEL } from "../SimulationPlot";
import { EmptyState } from "../ui/EmptyState";
import { Panel } from "../ui/Panel";
import { Hypotheses } from "./Hypotheses";
import { MISSING } from "./names";

export function Findings({ simulation: s }: { simulation: Simulation }) {
  const items = [
    ...s.marks.map(
      (m) =>
        `${MARK_LABEL[m.kind]}: ${s.markParameter ?? ""} zwischen ${m.low} und ${m.high}${m.change === null ? "" : ` (${m.change})`}`,
    ),
    ...(s.minimum ? [`Minimum: ${sampleText(s.minimum, "value")}`] : []),
    ...(s.maximum ? [`Maximum: ${sampleText(s.maximum, "value")}`] : []),
    ...(s.nonFinite ? [`Nicht endliche Werte: ${s.nonFinite}`] : []),
    ...(s.violations === null
      ? []
      : [`Verletzungen der Behauptung: ${s.violations}`]),
  ];
  return (
    <Panel label="Befunde" level={4}>
      {items.length === 0 ? (
        <EmptyState>
          {s.settings === null ? MISSING : "Keine Auffälligkeiten erfasst."}
        </EmptyState>
      ) : (
        <ul>
          {items.map((text, i) => (
            <li key={i}>{text}</li>
          ))}
        </ul>
      )}
      <Hypotheses simulation={s} />
    </Panel>
  );
}
