import type { RunList } from "../api";
import { publishNotice } from "../notices";
import { RUN_STATUS_LABEL } from "../statusLabels";

type Run = RunList["runs"][number];

/** Date and time of a run start; runs without one (older server) say so. */
function startText(startedAt: string | null | undefined): string {
  const date = new Date(startedAt ?? "");
  return Number.isNaN(date.getTime())
    ? "unbekannt"
    : date.toLocaleString("de-DE", {
        dateStyle: "medium",
        timeStyle: "medium",
      });
}

async function copyRunId(runId: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(runId);
    publishNotice({ kind: "success", text: "Run-ID kopiert." });
  } catch {
    // No clipboard outside a secure context or without permission.
    publishNotice({
      kind: "error",
      text: "Die Run-ID ließ sich nicht kopieren. Sie steht in der Liste zum Markieren.",
    });
  }
}

const startOf = (run: Run): number => Date.parse(run.started_at ?? "") || 0;

/**
 * The runs, newest first (F-15.27). Sorted here: other readers of `GET /runs` fold the runs in
 * the order of the server.
 */
export function RunTable({
  runs,
  selected,
  compared,
  onSelect,
  onToggleCompared,
}: {
  runs: readonly Run[];
  selected: string | null;
  compared: readonly string[];
  onSelect: (runId: string) => void;
  onToggleCompared: (runId: string) => void;
}) {
  return (
    <table className="run-table">
      <thead>
        <tr>
          <th scope="col">Titel</th>
          <th scope="col">Startzeit</th>
          <th scope="col">Status</th>
          <th scope="col">Letzte Sequenz</th>
          <th scope="col">Vergleichen</th>
        </tr>
      </thead>
      <tbody>
        {[...runs]
          .sort((a, b) => startOf(b) - startOf(a))
          .map((run) => (
            <tr key={run.run_id}>
              <td>
                <button
                  type="button"
                  className="run-select"
                  aria-pressed={run.run_id === selected}
                  // Titles repeat, so the ID tells the buttons apart.
                  aria-describedby={`run-id-${run.run_id}`}
                  onClick={() => onSelect(run.run_id)}
                >
                  {run.title ?? "Ohne Titel"}
                </button>
                <div className="run-id">
                  <code id={`run-id-${run.run_id}`}>{run.run_id}</code>
                  <button
                    type="button"
                    className="run-id-copy"
                    aria-label={`Run-ID ${run.run_id} kopieren`}
                    onClick={() => void copyRunId(run.run_id)}
                  >
                    Kopieren
                  </button>
                </div>
              </td>
              <td>
                <time dateTime={run.started_at ?? undefined}>
                  {startText(run.started_at)}
                </time>
              </td>
              <td>{RUN_STATUS_LABEL[run.status]}</td>
              <td>{run.last_sequence}</td>
              <td>
                <input
                  type="checkbox"
                  aria-label={`Run ${run.run_id} vergleichen`}
                  checked={compared.includes(run.run_id)}
                  onChange={() => onToggleCompared(run.run_id)}
                />
              </td>
            </tr>
          ))}
      </tbody>
    </table>
  );
}
