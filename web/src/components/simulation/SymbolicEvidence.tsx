import type { Calculation } from "../../symbolic";
import { TrustBadge } from "../SymbolicWorkspace";
import { EmptyState } from "../ui/EmptyState";
import { Panel } from "../ui/Panel";

/** Symbolic results of the runs, each with its own event and trust level. */
export function SymbolicEvidence({
  calculations,
}: {
  calculations: readonly Calculation[];
}) {
  return (
    <Panel label="Symbolik" level={3}>
      <p className="inspector-source">
        Event <code>symbolic.calculation.completed</code>
      </p>
      {calculations.length === 0 ? (
        <EmptyState>Keine symbolischen Rechnungen vorhanden.</EmptyState>
      ) : (
        <ul>
          {calculations.map((c) => (
            <li key={c.eventId}>
              <code>{c.expression.text}</code> → <code>{c.result.text}</code>{" "}
              <TrustBadge trust="SYMBOLICALLY_DERIVED" />
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
