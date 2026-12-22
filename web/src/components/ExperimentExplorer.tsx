import { useMemo, useState } from "react";
import { useAllRuns } from "../allRuns";
import { LoadError } from "./LoadError";
import { type Attempt, foldAttempts, searchAttempts } from "../experiments";
import { RunLink } from "./RunLink";

const MISSING = "nicht erfasst";

/** Renders a stored value; `null` and absent fields show as "nicht erfasst". */
function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return MISSING;
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function Fields({ label, data }: { label: string; data: object | null }) {
  return (
    <section aria-label={label}>
      <h4>{label}</h4>
      {data === null ? (
        <p>{MISSING}</p>
      ) : (
        <dl>
          {Object.entries(data).map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{show(value)}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}

function AttemptDetail({ attempt }: { attempt: Attempt }) {
  const { setup, ...start } = attempt.start as Record<string, unknown>;
  void setup;
  return (
    <article aria-label={`Versuch ${attempt.attemptId}`}>
      <h3>Versuch {attempt.attemptId}</h3>
      <p>
        Run <RunLink runId={attempt.runId} />
      </p>
      <Fields label="Start" data={start} />
      <Fields label="Setup" data={attempt.setup} />
      <section aria-label="Taktiken">
        <h4>Taktiken</h4>
        <p>
          {attempt.tactics.length === 0 ? MISSING : attempt.tactics.join(" · ")}
        </p>
        <p>Verifizierte Schritte: {attempt.verifiedSteps}</p>
      </section>
      <section aria-label="Werkzeuge">
        <h4>Werkzeuge</h4>
        <p>{attempt.tools.length === 0 ? MISSING : attempt.tools.join(", ")}</p>
      </section>
      <section aria-label="Fehler">
        <h4>Fehler</h4>
        {attempt.failures.length === 0 ? (
          <p>Keine abgelehnten Schritte.</p>
        ) : (
          <ul>
            {attempt.failures.map((f) => (
              <li key={f.stepId}>
                {f.failureCode ?? "UNCLASSIFIED"}: {f.message}
              </li>
            ))}
          </ul>
        )}
      </section>
      {attempt.outcome === null ? (
        <p role="status">Versuch läuft noch.</p>
      ) : (
        <Fields label="Ergebnis" data={attempt.outcome} />
      )}
    </article>
  );
}

/**
 * Experiment Explorer (ARCH §14.1; F-19.10): every proof attempt across runs, searchable by
 * attempt or run ID, agent, strategy, model, tactic or failure class, with the mandatory fields
 * of F-09.02. A run whose events fail to load is named, the other runs stay searchable.
 */
export function ExperimentExplorer({
  fetchFn = fetch,
}: {
  fetchFn?: typeof fetch;
}) {
  const state = useAllRuns(fetchFn);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const attempts = useMemo(
    () =>
      state.kind === "loaded"
        ? state.runs.flatMap((r) => foldAttempts(r.events))
        : [],
    [state],
  );
  if (state.kind === "loading") return <p role="status">Versuche laden …</p>;
  if (state.kind === "failed")
    return (
      <LoadError onRetry={state.retry}>
        Runs konnten nicht geladen werden.
      </LoadError>
    );
  const hits = searchAttempts(attempts, query);
  const detail = attempts.find((a) => a.attemptId === selected) ?? null;
  return (
    <section className="experiments-page" aria-label="Experiments">
      <h2>Experiments</h2>
      {state.failedRuns.length > 0 && (
        <p role="alert">
          Events nicht geladen für: {state.failedRuns.join(", ")}
        </p>
      )}
      <label>
        Suche
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Versuchs-ID, Run, Agent, Strategie, Modell, Taktik, Fehlerklasse"
        />
      </label>
      {hits.length === 0 ? (
        <p>Keine Versuche gefunden.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Versuch</th>
              <th>Run</th>
              <th>Agent</th>
              <th>Strategie</th>
              <th>Ende</th>
            </tr>
          </thead>
          <tbody>
            {hits.map((a) => (
              <tr key={a.attemptId}>
                <td>
                  <button
                    type="button"
                    onClick={() => setSelected(a.attemptId)}
                  >
                    {a.attemptId}
                  </button>
                </td>
                <td>
                  <RunLink runId={a.runId} />
                </td>
                <td>{show(a.agentId)}</td>
                <td>{show(a.strategyId)}</td>
                <td>
                  {a.outcome === null ? "läuft" : show(a.outcome.stop_reason)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {detail !== null && <AttemptDetail attempt={detail} />}
    </section>
  );
}
