import type { Calculation } from "../../symbolic";
import { TrustBadge } from "../SymbolicWorkspace";
import { EmptyState } from "../ui/EmptyState";
import { Panel } from "../ui/Panel";

/** Results of formal checks; kept apart from the symbolic ones because of their own event. */
export function FormalEvidence({
  calculations,
}: {
  calculations: readonly Calculation[];
}) {
  const checked = calculations.filter((c) => c.reconstruction !== null);
  return (
    <Panel label="Formale Prüfung" level={3}>
      <p className="inspector-source">
        Event <code>symbolic.reconstruction.completed</code>
      </p>
      {checked.length === 0 ? (
        <EmptyState>Kein Ergebnis einer formalen Prüfung vorhanden.</EmptyState>
      ) : (
        <ul>
          {checked.map((c) => (
            <li key={c.eventId}>
              <code>
                {c.expression.text} = {c.result.text}
              </code>{" "}
              {c.reconstruction?.proof ? (
                <>
                  <TrustBadge trust="FORMALLY_VERIFIED" /> Prüfergebnis{" "}
                  <code>{c.reconstruction.proof.resultId}</code>
                </>
              ) : (
                "Formal nicht bestätigt, damit nicht widerlegt."
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
