import { useState } from "react";
import { getReportPreview, getReports, listRuns } from "../api";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { ExplanationViewer } from "./ExplanationViewer";
import { ReportExport } from "./ReportExport";
import { ReportPreview } from "./ReportPreview";
import { Button } from "./ui/Button";
import { DataTable } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";
import { Panel } from "./ui/Panel";

/**
 * Research Reports (UI §2.1, §13.4; F-21.08): the report versions of one run, newest first, with
 * a preview of the chosen version and its exports. Versions are immutable.
 */
export function ResearchReports({
  fetchFn = fetch,
  initialRunId = null,
  onSelectRun,
}: {
  fetchFn?: typeof fetch;
  initialRunId?: string | null;
  /** Tells the shell which run was picked, so the URL names it. */
  onSelectRun?: (runId: string) => void;
}) {
  const runList = useLoad(listRuns, fetchFn, "");
  const [chosenRun, setChosenRun] = useState(initialRunId);
  // A run named from outside (address, back button) replaces the chosen one.
  const [seenRun, setSeenRun] = useState(initialRunId);
  if (initialRunId !== seenRun) {
    setSeenRun(initialRunId);
    setChosenRun(initialRunId);
  }
  const runs = runList.data?.runs;

  if (runs === undefined)
    return runList.error === undefined ? (
      <p role="status">Runs laden …</p>
    ) : (
      <ErrorState onRetry={runList.reload}>
        Runs konnten nicht geladen werden.
      </ErrorState>
    );
  const runId =
    runs.find((run) => run.run_id === chosenRun)?.run_id ?? runs[0]?.run_id;

  return (
    <Panel label="Research Reports" title="Research Reports" level={2}>
      {runId === undefined ? (
        <EmptyState>Keine Runs vorhanden.</EmptyState>
      ) : (
        <>
          <Field label="Run">
            <select
              value={runId}
              onChange={(event) => {
                setChosenRun(event.target.value);
                onSelectRun?.(event.target.value);
              }}
            >
              {runs.map((run) => (
                <option key={run.run_id} value={run.run_id}>
                  {run.title ?? run.run_id}
                  {run.started_at
                    ? ` · ${new Date(run.started_at).toLocaleString("de-DE")}`
                    : ""}
                </option>
              ))}
            </select>
          </Field>
          <RunReports key={runId} runId={runId} fetchFn={fetchFn} />
        </>
      )}
    </Panel>
  );
}

function RunReports({
  runId,
  fetchFn,
}: {
  runId: string;
  fetchFn: typeof fetch;
}) {
  const list = useLoad((f) => getReports(runId, f), fetchFn, runId);
  const [chosen, setChosen] = useState<number | null>(null);
  const versions = [...(list.data?.reports ?? [])].reverse();
  const version = chosen ?? versions[0]?.version ?? null;
  const preview = useLoad(
    (f) => getReportPreview(runId, version!, f),
    fetchFn,
    version === null ? null : `${runId}/${version}`,
  );

  if (list.data === undefined)
    return list.error === undefined ? (
      <p role="status">Berichte laden …</p>
    ) : (
      <ErrorState onRetry={list.reload}>{errorText(list.error)}</ErrorState>
    );
  const reload = (
    <>
      <Button onClick={list.reload}>Liste neu laden</Button>
      {list.error !== undefined && (
        <ErrorState>
          Liste nicht aktualisiert. {errorText(list.error)}
        </ErrorState>
      )}
    </>
  );
  if (version === null)
    return (
      <>
        <EmptyState>
          Für diesen Run gibt es noch keinen Bericht. Er entsteht nach einem
          geprüften Beweis und braucht danach etwas Zeit.
        </EmptyState>
        {reload}
      </>
    );
  return (
    <>
      {reload}
      <DataTable
        aria-label="Berichtsversionen"
        columns={["Version", "Erstellt", "Herleitung", "Vorschau"]}
      >
        <tbody>
          {versions.map((report) => (
            <tr key={report.version}>
              <td>{report.version}</td>
              <td>{new Date(report.created_at).toLocaleString("de-DE")}</td>
              <td>{report.complete ? "vollständig" : "unvollständig"}</td>
              <td>
                <Button
                  aria-pressed={report.version === version}
                  onClick={() => setChosen(report.version)}
                >
                  Version {report.version} anzeigen
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      <ReportExport
        key={version}
        runId={runId}
        version={version}
        fetchFn={fetchFn}
      />
      <ExplanationViewer
        key={`explanations-${version}`}
        runId={runId}
        version={version}
        fetchFn={fetchFn}
      />
      {preview.data ? (
        <ReportPreview blocks={preview.data.blocks} />
      ) : preview.error === undefined ? (
        <p role="status">Vorschau laden …</p>
      ) : (
        <ErrorState onRetry={preview.reload}>
          {errorText(preview.error)}
        </ErrorState>
      )}
    </>
  );
}
