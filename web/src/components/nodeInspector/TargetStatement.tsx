import { Latex } from "../Latex";
import { EmptyState } from "../ui/EmptyState";
import { Panel } from "../ui/Panel";

/** Statement of the node in LaTeX (UI §7.1 point 1; F-17.01). */
export function TargetStatement({ latex }: { latex: string | null }) {
  return (
    <Panel label="Zielaussage" level={4}>
      {latex === null ? (
        <EmptyState>
          Keine LaTeX-Fassung für diesen Knoten, siehe Lean-Aussage.
        </EmptyState>
      ) : (
        <Latex source={latex} testId="inspector-latex" />
      )}
    </Panel>
  );
}
