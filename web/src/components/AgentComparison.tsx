import { useState } from "react";
import {
  comparability,
  type Budget,
  type ProfileEntry,
} from "../agentComparison";

const NOT_RECORDED = "nicht erfasst";

function budgetText(budget: Budget | null): string {
  if (budget === null) return NOT_RECORDED;
  const tokens =
    budget.tokens === null ? "kein Tokenlimit" : `${budget.tokens} Tokens`;
  return `${budget.modelCalls} Modellaufrufe, ${tokens}, ${budget.runtimeSeconds} s`;
}

const percent = (rate: number | null) =>
  rate === null ? "keine Ziele" : `${Math.round(rate * 100)} %`;

function failureText(failures: Readonly<Record<string, number>>): string {
  const parts = Object.entries(failures)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([code, count]) => `${code} ${count}`);
  return parts.length === 0 ? "keine" : parts.join(", ");
}

/**
 * Comparison of agent profiles by success, cost and failure classes (UI §20; F-18.08). Entries
 * are compared only under one known budget; with different or unknown budgets the table still
 * shows the values but names the comparison as not comparable.
 */
export function AgentComparison({
  entries,
}: {
  entries: readonly ProfileEntry[];
}) {
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const chosen = entries.filter((e) => picked.has(e.key));
  const result = comparability(chosen);
  const toggle = (key: string) =>
    setPicked((prev) => {
      const next = new Set(prev);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  return (
    <section aria-label="Agentenvergleich">
      <h3>Agentenvergleich</h3>
      {entries.length === 0 ? (
        <p>Keine Agenten zum Vergleichen.</p>
      ) : (
        <ul>
          {entries.map((e) => (
            <li key={e.key}>
              <label>
                <input
                  type="checkbox"
                  checked={picked.has(e.key)}
                  onChange={() => toggle(e.key)}
                />{" "}
                {e.agentId} {e.agentVersion} ({e.runId})
              </label>
            </li>
          ))}
        </ul>
      )}
      {chosen.length > 0 &&
        (result.comparable ? (
          <p>Gleiches Budget: {budgetText(result.budget)}.</p>
        ) : (
          <p role="alert" data-comparable="false">
            Nicht vergleichbar: {result.reason}
          </p>
        ))}
      {chosen.length > 0 && (
        <table>
          <thead>
            <tr>
              <th scope="col">Agent</th>
              <th scope="col">Run</th>
              <th scope="col">Budget</th>
              <th scope="col">Erfolg</th>
              <th scope="col">Tokens</th>
              <th scope="col">Kosten</th>
              <th scope="col">Fehlerklassen</th>
            </tr>
          </thead>
          <tbody>
            {chosen.map((e) => (
              <tr key={e.key} data-profile={e.key}>
                <td>
                  {e.agentId} {e.agentVersion}
                </td>
                <td>{e.runId}</td>
                <td>{budgetText(e.budget)}</td>
                <td>
                  {percent(e.successRate)} ({e.goalsVerified} von{" "}
                  {e.goalsCreated})
                </td>
                <td>{e.tokens}</td>
                <td>{e.cost ?? NOT_RECORDED}</td>
                <td>{failureText(e.failures)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
