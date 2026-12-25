import { useState } from "react";
import {
  ApiRequestError,
  downloadReport,
  getReports,
  type ExportFormat,
} from "../api";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";

const FORMATS: readonly (readonly [ExportFormat, string, string])[] = [
  ["markdown", "Markdown", "md"],
  ["latex", "LaTeX", "tex"],
  ["pdf", "PDF", "pdf"],
  ["lean", "Lean", "lean"],
];

const NO_SOURCE_MESSAGE = "the report has no proof with a confirmed source";

export const NO_LEAN_SOURCE =
  "Kein Lean-Export: Diese Version hat keinen Beweis mit bestätigter Quelle.";

export const NO_REPORT =
  "Kein Export: Für diesen Run gibt es noch keinen Bericht. Er entsteht nach einem geprüften Beweis und braucht danach etwas Zeit.";

function save(file: Blob, name: string) {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  // The browser has read the address by the next task.
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

/**
 * Download one report version in each format (UI §13.4; F-21.08, F-15.37). A refused download
 * says why next to the buttons instead of saving the error as a file.
 */
export function ReportExport({
  runId,
  version,
  fetchFn = fetch,
}: {
  runId: string;
  version: number;
  fetchFn?: typeof fetch;
}) {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const download = async (format: ExportFormat, suffix: string) => {
    setBusy(true);
    setFailure(null);
    try {
      const file = await downloadReport(runId, version, format, fetchFn);
      save(file, `report-${runId}-v${version}.${suffix}`);
    } catch (error) {
      const missing =
        format === "lean" &&
        error instanceof ApiRequestError &&
        // Other 404s, such as a lost artifact, keep the reason of the server.
        error.message === NO_SOURCE_MESSAGE;
      setFailure(missing ? NO_LEAN_SOURCE : errorText(error));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div
      className="report-export"
      role="group"
      aria-label={`Export von Version ${version}`}
    >
      <span>Version {version} herunterladen:</span>
      {FORMATS.map(([format, label, suffix]) => (
        <Button
          key={format}
          disabled={busy}
          onClick={() => void download(format, suffix)}
        >
          {label}
        </Button>
      ))}
      <span role="status">{busy ? "Datei wird erzeugt …" : ""}</span>
      {failure && <ErrorState>{failure}</ErrorState>}
    </div>
  );
}

/** The exports of the newest report version of a run (F-15.37), or why there is none. */
export function RunExport({
  runId,
  lastSequence,
  fetchFn = fetch,
}: {
  runId: string;
  /** A new event of the run may be a new report version. */
  lastSequence: number;
  fetchFn?: typeof fetch;
}) {
  const list = useLoad(
    (f) => getReports(runId, f),
    fetchFn,
    runId,
    lastSequence,
  );
  if (list.data === undefined)
    return list.error === undefined ? (
      <p role="status">Berichte laden …</p>
    ) : (
      <ErrorState onRetry={list.reload}>{errorText(list.error)}</ErrorState>
    );
  const newest = list.data.reports.at(-1);
  if (newest === undefined) return <p role="status">{NO_REPORT}</p>;
  return (
    <ReportExport
      key={newest.version}
      runId={runId}
      version={newest.version}
      fetchFn={fetchFn}
    />
  );
}
