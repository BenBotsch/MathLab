import { useMemo, useState } from "react";
import { downloadCounterexample } from "../api";
import { useAllRuns } from "../allRuns";
import { counterexamplesOf, type CounterexampleInfo } from "../counterexamples";
import { errorText } from "../errorText";
import { hypothesesOf, type HypothesisInfo } from "../hypothesis";
import { saveFile } from "../saveFile";
import { simulationsOf, type MarkKind, type Simulation } from "../simulation";
import { RunLink } from "./RunLink";
import { MARK_LABEL } from "./SimulationPlot";
import { MISSING, nameOf } from "./simulation/names";
import { Button } from "./ui/Button";
import { DataTable } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

export const NO_CONDITIONS =
  "Kein Export: Zu diesem Gegenbeispiel sind keine Bedingungen erfasst.";

const CHECK = {
  VERIFIED: { label: "Formal geprüft", role: "success", sign: "✓" },
  REJECTED: { label: "Prüfung abgelehnt", role: "danger", sign: "✗" },
  OPEN: {
    label: "Kandidat, nicht formal geprüft",
    role: "discovery",
    sign: "∼",
  },
} as const;

/** Status of the formal check with sign and label, so it does not rely on colour (UI §14.2). */
function CheckBadge({ check }: { check: CounterexampleInfo["check"] }) {
  const { label, role, sign } = CHECK[check ?? "OPEN"];
  return (
    <span className="status-badge" data-role={role}>
      <span aria-hidden="true">{sign}</span>
      <span>{label}</span>
    </span>
  );
}

/** Leads to the run overview, where the hypothesis inspector shows the hypotheses. */
function HypothesisLinks({
  runId,
  hypotheses,
}: {
  runId: string;
  hypotheses: readonly HypothesisInfo[];
}) {
  return hypotheses.length === 0 ? (
    <>{MISSING}</>
  ) : (
    <>
      {hypotheses.map((h) => (
        <div key={h.id}>
          <RunLink runId={runId}>{h.statement}</RunLink>
        </div>
      ))}
    </>
  );
}

function CounterexampleExport({
  counterexample: { id, runId, conditions },
  fetchFn,
}: {
  counterexample: CounterexampleInfo;
  fetchFn: typeof fetch;
}) {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  if (conditions === null) return <p>{NO_CONDITIONS}</p>;
  const download = async () => {
    setBusy(true);
    setFailure(null);
    try {
      const file = await downloadCounterexample(runId, id, fetchFn);
      saveFile(file, `counterexample-${id}.json`);
    } catch (error) {
      setFailure(errorText(error));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button disabled={busy} onClick={() => void download()}>
        Mit Bedingungen exportieren
      </Button>
      <p className="inspector-source">
        Nachrechnen mit{" "}
        <code>mathlab counterexamples reproduce counterexample-{id}.json</code>
      </p>
      {failure && <ErrorState>{failure}</ErrorState>}
    </>
  );
}

function CounterexampleView({
  counterexample: c,
  hypotheses,
  simulation,
  fetchFn,
}: {
  counterexample: CounterexampleInfo;
  hypotheses: readonly HypothesisInfo[];
  simulation: Simulation | undefined;
  fetchFn: typeof fetch;
}) {
  const point =
    c.assignment.map(([name, value]) => `${name} = ${value}`).join(", ") ||
    c.id;
  return (
    <article
      className="counterexample"
      aria-label={`Gegenbeispiel ${point}`}
      data-check={c.check ?? "OPEN"}
    >
      <h4>
        <code>{point}</code> <CheckBadge check={c.check} />
      </h4>
      <dl className="run-facts">
        <div>
          <dt>Verletzte Aussage</dt>
          <dd>
            {c.conditions === null ? (
              c.description || MISSING
            ) : (
              <code>{c.conditions.claim}</code>
            )}
          </dd>
        </div>
        <div>
          <dt>Variablen</dt>
          <dd>
            {c.conditions?.variables
              .map((v) => `${v.symbol}: ${v.domain}`)
              .join(", ") ?? MISSING}
          </dd>
        </div>
        <div>
          <dt>Voraussetzungen</dt>
          <dd>
            {c.conditions === null
              ? MISSING
              : c.conditions.hypotheses.join("; ") || "keine"}
          </dd>
        </div>
        <div>
          <dt>Hypothese</dt>
          <dd>
            <HypothesisLinks runId={c.runId} hypotheses={hypotheses} />
          </dd>
        </div>
        <div>
          <dt>Gefunden durch</dt>
          <dd>
            {c.source ?? MISSING}
            {simulation && `, ${nameOf(simulation)}`}
          </dd>
        </div>
        <div>
          <dt>Run</dt>
          <dd>
            <RunLink runId={c.runId} /> ·{" "}
            <time dateTime={c.timestamp}>{c.timestamp}</time>
          </dd>
        </div>
      </dl>
      <CounterexampleExport counterexample={c} fetchFn={fetchFn} />
    </article>
  );
}

/** Findings of a study by kind, e.g. `Kritischer Parameter: 2`. */
function markText({ marks }: Simulation): string {
  const counts = new Map<MarkKind, number>();
  for (const { kind } of marks) counts.set(kind, (counts.get(kind) ?? 0) + 1);
  return (
    [...counts].map(([kind, n]) => `${MARK_LABEL[kind]}: ${n}`).join(", ") ||
    "keine"
  );
}

function StudyRow({
  study,
  counterexamples,
}: {
  study: Simulation;
  /** Counterexamples taken from the samples of this study. */
  counterexamples: number;
}) {
  const violations =
    study.violations ?? study.samples.filter((s) => s.violates).length;
  return (
    <tr>
      <td>{nameOf(study)}</td>
      <td>{study.markParameter ?? MISSING}</td>
      <td>{study.count ?? study.samples.length}</td>
      <td>{markText(study)}</td>
      <td>
        {violations === 0 ? (
          "keine"
        ) : (
          <span className="status-badge" data-role="warning">
            <span aria-hidden="true">!</span>
            <span>
              {violations}, davon {counterexamples} als Gegenbeispiel
            </span>
          </span>
        )}
      </td>
      <td>
        <HypothesisLinks runId={study.runId} hypotheses={study.hypotheses} />
      </td>
      <td>
        <RunLink runId={study.runId} />
      </td>
    </tr>
  );
}

const byRun = (events: Parameters<typeof counterexamplesOf>[0]) => ({
  studies: simulationsOf(events),
  counterexamples: counterexamplesOf(events),
  hypotheses: hypothesesOf(events),
});

/**
 * Parameter studies and counterexamples of every run (UI §2.1, §11.2; F-21.10), newest
 * counterexample first. The server writes the exported file; the page only offers it.
 */
export function CounterexampleLaboratory({
  fetchFn = fetch,
}: {
  fetchFn?: typeof fetch;
}) {
  const state = useAllRuns(fetchFn);
  const { studies, counterexamples, hypotheses } = useMemo(() => {
    const runs =
      state.kind === "loaded" ? state.runs.map((r) => byRun(r.events)) : [];
    return {
      studies: runs.flatMap((r) => r.studies),
      counterexamples: runs
        .flatMap((r) => r.counterexamples)
        .sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp)),
      hypotheses: runs.flatMap((r) => r.hypotheses),
    };
  }, [state]);
  if (state.kind === "loading")
    return <p role="status">Studien und Gegenbeispiele laden …</p>;
  if (state.kind === "failed")
    return (
      <ErrorState onRetry={state.retry}>
        Runs konnten nicht geladen werden.
      </ErrorState>
    );
  return (
    <Panel label="Parameterstudien und Gegenbeispiele" level={2}>
      <p className="placeholder">
        Ein Gegenbeispiel widerlegt eine Aussage erst, wenn Lean es bestätigt
        hat. Bis dahin ist es ein berechneter Kandidat.
      </p>
      {state.failedRuns.length > 0 && (
        <ErrorState>
          Events nicht geladen für: {state.failedRuns.join(", ")}
        </ErrorState>
      )}
      <Panel label="Gegenbeispiele" level={3}>
        {counterexamples.length === 0 ? (
          <EmptyState>Keine Gegenbeispiele vorhanden.</EmptyState>
        ) : (
          counterexamples.map((c) => (
            <CounterexampleView
              key={c.id}
              counterexample={c}
              hypotheses={hypotheses.filter((h) =>
                h.counterexamples.some((own) => own.id === c.id),
              )}
              simulation={studies.find((s) => s.id === c.simulationId)}
              fetchFn={fetchFn}
            />
          ))
        )}
      </Panel>
      <Panel label="Parameterstudien" level={3}>
        {studies.length === 0 ? (
          <EmptyState>Keine Parameterstudien vorhanden.</EmptyState>
        ) : (
          <DataTable
            columns={[
              "Studie",
              "Parameter",
              "Punkte",
              "Auffälligkeiten",
              "Verletzungen",
              "Hypothese",
              "Run",
            ]}
          >
            <tbody>
              {studies.map((s) => (
                <StudyRow
                  key={s.id}
                  study={s}
                  counterexamples={
                    counterexamples.filter((c) => c.simulationId === s.id)
                      .length
                  }
                />
              ))}
            </tbody>
          </DataTable>
        )}
      </Panel>
    </Panel>
  );
}
