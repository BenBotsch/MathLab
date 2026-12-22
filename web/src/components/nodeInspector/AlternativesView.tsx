import type { Alternative, StepCheck } from "../../inspector";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/EmptyState";
import { Panel } from "../ui/Panel";

const ALTERNATIVE_GROUP: readonly [StepCheck, string][] = [
  ["VERIFIED", "Verifiziert"],
  ["REJECTED", "Abgelehnt"],
  ["UNCHECKED", "Nicht geprüft"],
];

/**
 * Other known continuations of the node's goal, separated by verification status (UI §7.1
 * point 9; F-17.07). Only the verifier's events put an alternative under "Verifiziert".
 */
export function AlternativesView({
  groups,
  onSeek,
}: {
  groups: Record<StepCheck, Alternative[]>;
  onSeek?: ((sequence: number) => void) | undefined;
}) {
  const total = ALTERNATIVE_GROUP.reduce((n, [c]) => n + groups[c].length, 0);
  return (
    <Panel label="Alternativen" level={4}>
      {total === 0 ? (
        <EmptyState>Keine alternativen Fortsetzungen bekannt.</EmptyState>
      ) : (
        ALTERNATIVE_GROUP.filter(([c]) => groups[c].length > 0).map(
          ([check, label]) => (
            <div key={check} role="group" aria-label={label}>
              <h5>
                {label} ({groups[check].length})
              </h5>
              <ul className="alternative-list">
                {groups[check].map((a) => (
                  <li key={a.expansionId} data-status={a.check}>
                    {a.method ?? "Methode nicht erfasst"}:{" "}
                    <code>{a.tactic}</code>
                    {onSeek && (
                      <>
                        {" "}
                        <Button onClick={() => onSeek(a.sequence)}>
                          In Timeline zeigen (#{a.sequence})
                        </Button>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ),
        )
      )}
    </Panel>
  );
}
