import type { AttemptInfo } from "../../attempt";
import { NOT_RECORDED } from "./notRecorded";

/**
 * Parameters of the method, from the same attempt as the node's tactic (UI §7.1 point 3; F-17.11).
 * Without recorded parameters it says so and shows no values; an empty record means none used.
 */
export function Parameters({ info }: { info: AttemptInfo | null }) {
  const params = info?.strategyParameters ?? null;
  if (params === null) return <>{NOT_RECORDED}</>;
  const entries = Object.entries(params).sort(([a], [b]) => a.localeCompare(b));
  if (entries.length === 0) return <>keine</>;
  return (
    <ul className="inspector-parameters" aria-label="Parameter">
      {entries.map(([name, v]) => (
        <li key={name}>
          <code>
            {name} = {JSON.stringify(v)}
          </code>
        </li>
      ))}
    </ul>
  );
}
