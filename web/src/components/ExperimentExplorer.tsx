import { useMemo, useState } from "react";
import { useAllRuns } from "../allRuns";
import { type Attempt, foldAttempts, searchAttempts } from "../experiments";
import { RunLink } from "./RunLink";
import { Button } from "./ui/Button";
import { DataTable } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";
import { Panel } from "./ui/Panel";

const MISSING = "nicht erfasst";

/** Renders a stored value; `null` and absent fields show as "nicht erfasst". */
function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return MISSING;
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function Fields({ label, data }: { label: string; data: object | null }) {
  return (
    <Panel label={label} level={4}>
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
    </Panel>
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
      <Panel label="Taktiken" level={4}>
        <p>
          {attempt.tactics.length === 0 ? MISSING : attempt.tactics.join(" · ")}
        </p>
        <p>Verifizierte Schritte: {attempt.verifiedSteps}</p>
      </Panel>
      <Panel label="Werkzeuge" level={4}>
        <p>{attempt.tools.length === 0 ? MISSING : attempt.tools.join(", ")}</p>
      </Panel>
      <Panel label="Fehler" level={4}>
        {attempt.failures.length === 0 ? (
          <EmptyState>Keine abgelehnten Schritte.</EmptyState>
        ) : (
          <ul>
            {attempt.failures.map((f) => (
              <li key={f.stepId}>
                {f.failureCode ?? "UNCLASSIFIED"}: {f.message}
              </li>
            ))}
          </ul>
        )}
      </Panel>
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
      <ErrorState onRetry={state.retry}>
        Runs konnten nicht geladen werden.
      </ErrorState>
    );
  const hits = searchAttempts(attempts, query);
  const detail = attempts.find((a) => a.attemptId === selected) ?? null;
  return (
    <Panel className="experiments-page" label="Experiments" level={2}>
      {state.failedRuns.length > 0 && (
        <ErrorState>
          Events nicht geladen für: {state.failedRuns.join(", ")}
        </ErrorState>
      )}
      <Field label="Suche">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Versuchs-ID, Run, Agent, Strategie, Modell, Taktik, Fehlerklasse"
        />
      </Field>
      {hits.length === 0 ? (
        <EmptyState>Keine Versuche gefunden.</EmptyState>
      ) : (
        <DataTable columns={["Versuch", "Run", "Agent", "Strategie", "Ende"]}>
          <tbody>
            {hits.map((a) => (
              <tr key={a.attemptId}>
                <td>
                  <Button onClick={() => setSelected(a.attemptId)}>
                    {a.attemptId}
                  </Button>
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
        </DataTable>
      )}
      {detail !== null && <AttemptDetail attempt={detail} />}
    </Panel>
  );
}
