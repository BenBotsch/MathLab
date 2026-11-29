import { useEffect, useState } from "react";
import { ApiRequestError, listRuns, type RunList } from "./api";
import { GlobalNav } from "./components/GlobalNav";
import { ProofGraph } from "./components/ProofGraph";
import { RunHeader } from "./components/RunHeader";
import { StatusCards } from "./components/StatusCards";
import { ThemeSelect } from "./components/ThemeSelect";
import { Workspace } from "./components/Workspace";
import { DEFAULT_PAGE, findEntry } from "./navigation";

type State =
  | { kind: "loading" }
  | { kind: "loaded"; runs: RunList["runs"] }
  | { kind: "failed"; message: string };

/**
 * Research shell: a thin header, the global navigation and the workspace (F-15.01, F-15.02,
 * F-15.03, F-15.06). Only "Active Runs" is implemented; it loads the run list and shows it unchanged.
 */
export function App({ fetchFn = fetch }: { fetchFn?: typeof fetch }) {
  const [page, setPage] = useState(DEFAULT_PAGE);
  const entry = findEntry(page);
  return (
    <div className="shell">
      <header className="shell-header">
        <h1>MathLab</h1>
        <ThemeSelect />
      </header>
      <div className="shell-body">
        <GlobalNav current={page} onSelect={setPage} />
        <main className="workspace">
          {entry?.implemented ? (
            <Workspace
              agents={<Pending zone="Agent Explorer" />}
              canvas={<RunsPage fetchFn={fetchFn} />}
              inspector={<Pending zone="Detail Inspector" />}
              timeline={<Pending zone="Timeline & Console" />}
            />
          ) : (
            <>
              <h2>{entry?.label}</h2>
              <p className="placeholder">
                Diese Ansicht ist noch nicht umgesetzt.
              </p>
            </>
          )}
        </main>
      </div>
    </div>
  );
}

/** Placeholder of a workspace zone whose content comes with a later feature. */
function Pending({ zone }: { zone: string }) {
  return (
    <>
      <h3>{zone}</h3>
      <p className="placeholder">Noch nicht umgesetzt.</p>
    </>
  );
}

/** Active Runs: the run list from GET /runs (F-15.01); a selected run shows its header (F-15.04)
 * status cards (F-15.05) and its proof graph (F-16.01). */
function RunsPage({ fetchFn }: { fetchFn: typeof fetch }) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listRuns(fetchFn).then(
      (list) => active && setState({ kind: "loaded", runs: list.runs }),
      (err: unknown) => {
        const message =
          err instanceof ApiRequestError
            ? `${err.error}: ${err.message}`
            : "Backend nicht erreichbar";
        if (active) setState({ kind: "failed", message });
      },
    );
    return () => {
      active = false;
    };
  }, [fetchFn]);

  return (
    <>
      {selected && (
        <>
          <RunHeader runId={selected} fetchFn={fetchFn} />
          <StatusCards runId={selected} fetchFn={fetchFn} />
          <ProofGraph runId={selected} fetchFn={fetchFn} />
        </>
      )}
      <h2>Runs</h2>
      {state.kind === "loading" && <p>Lade Runs …</p>}
      {state.kind === "failed" && <p role="alert">{state.message}</p>}
      {state.kind === "loaded" && state.runs.length === 0 && (
        <p>Keine Runs vorhanden.</p>
      )}
      {state.kind === "loaded" && state.runs.length > 0 && (
        <table>
          <thead>
            <tr>
              <th scope="col">Run</th>
              <th scope="col">Status</th>
              <th scope="col">Letzte Sequenz</th>
            </tr>
          </thead>
          <tbody>
            {state.runs.map((run) => (
              <tr key={run.run_id}>
                <td>
                  <button
                    type="button"
                    className="run-select"
                    aria-pressed={run.run_id === selected}
                    onClick={() => setSelected(run.run_id)}
                  >
                    <code>{run.run_id}</code>
                  </button>
                </td>
                <td>{run.status}</td>
                <td>{run.last_sequence}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
