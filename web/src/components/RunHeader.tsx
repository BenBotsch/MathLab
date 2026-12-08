import { useCallback, useEffect, useState } from "react";
import {
  ApiRequestError,
  getRun,
  sendCommand,
  type CommandType,
  type OperatingMode,
  type RunDetail,
  type RunStatus,
} from "../api";
import { useDetailLevel } from "../detailLevel";
import { useClientStore } from "../state";
import { confirmationText } from "../confirmation";
import { BudgetControl } from "./BudgetControl";
import { ConfirmDialog } from "./ConfirmDialog";

export const MODE_LABELS: Record<OperatingMode, string> = {
  BLIND_REDISCOVERY: "Blind Rediscovery",
  ASSISTED_REDISCOVERY: "Assisted Rediscovery",
  ALTERNATIVE_PROOF: "Alternative Proof",
  CONJECTURE_RESEARCH: "Conjecture Research",
  MATHEMATICAL_EXPLORATION: "Mathematical Exploration",
};

export const STATUS_LABELS: Record<RunStatus, string> = {
  RUNNING: "Running",
  PAUSED: "Paused",
  COMPLETED: "Completed",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
};

/** Seconds as "1 h 2 min 3 s", leaving out leading zero units. */
export function formatDuration(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const parts = [h && `${h} h`, (h || m) && `${m} min`, `${s} s`];
  return parts.filter(Boolean).join(" ");
}

export function errorText(err: unknown): string {
  return err instanceof ApiRequestError
    ? `${err.error}: ${err.message}`
    : "Backend nicht erreichbar";
}

/**
 * Header of a research run (UI §3.2; F-15.04). Every value comes from `GET /runs/{run_id}`; the
 * counters are the F-09.05 run metrics, like the status cards (F-14.19).
 * Pause, Resume and Stop send commands (F-20.01); the status shown changes only with the
 * server's acknowledgement (UI §10.2). Stop opens the confirmation dialog of F-20.09 and is
 * sent only after it is confirmed. The budget shows the current limits; `BudgetControl` changes
 * them (F-20.12). Export and run comparison are visible but disabled until F-13.05
 * and F-11.14. The run detail lives in the server state of the client store (F-15.15); only
 * the command in flight, its error and the open confirmation are local interaction state.
 */
export function RunHeader({
  runId,
  fetchFn = fetch,
  replayAt = null,
}: {
  runId: string;
  fetchFn?: typeof fetch;
  /** Replay sequence (F-19.07): the header is read-only and sends no command. */
  replayAt?: number | null;
}) {
  const replay = replayAt !== null;
  const { state, dispatch } = useClientStore();
  const level = useDetailLevel();
  const [sending, setSending] = useState(false);
  const [commandError, setCommandError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<CommandType | null>(null);

  const reload = useCallback(
    () =>
      getRun(runId, fetchFn).then(
        (run) => dispatch({ kind: "server/run-loaded", detail: run }),
        (err: unknown) =>
          dispatch({
            kind: "server/run-failed",
            runId,
            message: errorText(err),
          }),
      ),
    [runId, fetchFn, dispatch],
  );

  useEffect(() => {
    setCommandError(null);
    void reload();
  }, [reload]);

  const error = state.server.runErrors[runId];
  const loaded = state.server.runs[runId];
  if (error !== undefined) return <p role="alert">{error}</p>;
  if (loaded === undefined) return <p>Lade Run …</p>;
  // A narrowed `const`, so the command handlers below see a loaded run.
  const run: RunDetail = loaded;
  const created = run.created ?? null;
  const remaining = run.remaining ?? null;
  const limits = run.limits ?? null;

  /** Send `type` at once, or ask first if it needs a confirmation. */
  function request(type: CommandType) {
    if (replay) return;
    if (confirmationText({ kind: "command", type }) === null) void send(type);
    else setConfirming(type);
  }

  async function send(type: CommandType) {
    setConfirming(null);
    // A historical state is read-only (UI §9.3): no command leaves the client in replay.
    if (replay) return;
    setSending(true);
    setCommandError(null);
    try {
      const ack = await sendCommand(
        run.run_id,
        type,
        run.state_version,
        type === "run.stop" ? { confirm: true } : {},
        fetchFn,
      );
      dispatch({
        kind: "server/run-loaded",
        detail: {
          ...run,
          status: ack.run_status,
          state_version: ack.state_version,
        },
      });
    } catch (err) {
      setCommandError(errorText(err));
    } finally {
      setSending(false);
    }
    await reload();
  }

  const active = run.status === "RUNNING" || run.status === "PAUSED";
  return (
    <header className="run-header" aria-label="Run-Header">
      <div className="run-title">
        <h2>{created?.title ?? "Unbekanntes Problem"}</h2>
        <span className="run-view-mode" data-replay={replay}>
          {replay
            ? `Replay · Sequenz ${replayAt} · schreibgeschützt`
            : "Live-Ansicht"}
        </span>
      </div>
      <dl className="run-facts">
        <div>
          <dt>Run-ID</dt>
          <dd>
            <code>{run.run_id}</code>
          </dd>
        </div>
        {created?.forked_from && (
          <div>
            <dt>Herkunft</dt>
            <dd>
              {created.forked_from.sequence === null
                ? "Re-Run von "
                : `Fork ab Sequenz ${created.forked_from.sequence} von `}
              <code>{created.forked_from.run_id}</code>
            </dd>
          </div>
        )}
        <div>
          <dt>Modus</dt>
          <dd>{created ? MODE_LABELS[created.mode] : "unbekannt"}</dd>
        </div>
        <div>
          <dt>Status</dt>
          <dd data-status={run.status}>{STATUS_LABELS[run.status]}</dd>
        </div>
        <div>
          <dt>Budget</dt>
          <dd>
            {limits
              ? `${limits.model_calls} Modellaufrufe, ${formatDuration(limits.runtime_seconds)}`
              : created
                ? `${created.max_model_calls} Modellaufrufe, ${formatDuration(created.max_runtime_seconds)}`
                : "unbekannt"}
          </dd>
        </div>
        <div>
          <dt>Verbleibend</dt>
          <dd>
            {remaining
              ? `${remaining.model_calls} Modellaufrufe, ${formatDuration(remaining.runtime_seconds)}`
              : "unbekannt"}
          </dd>
        </div>
        <div>
          <dt>Aktive Agenten</dt>
          <dd>{run.run_metrics.agents_active}</dd>
        </div>
        <div>
          <dt>Suchversuche</dt>
          <dd>{run.run_metrics.proof_attempts}</dd>
        </div>
        <div>
          <dt>Verifizierte Lemmata</dt>
          <dd>{run.run_metrics.verified_lemmas}</dd>
        </div>
        <div>
          <dt>Offene Ziele</dt>
          <dd>{run.run_metrics.open_obligations}</dd>
        </div>
      </dl>
      <p className="run-statement">
        {created?.natural_statement ?? "Keine natürliche Zielaussage."}
      </p>
      {created && (
        // Inspect opens the formalisation; the user can still toggle it (F-15.08).
        <details
          className="run-formal"
          key={level === "inspect" ? "inspect" : "other"}
          open={level === "inspect" || undefined}
        >
          <summary>Formalisierung</summary>
          <pre>
            <code>{created.lean_code}</code>
          </pre>
          <p>
            Hash: <code>{created.statement_hash}</code>
          </p>
        </details>
      )}
      <div className="run-controls" role="toolbar" aria-label="Run-Steuerung">
        <button
          type="button"
          disabled={replay || sending || run.status !== "RUNNING"}
          onClick={() => request("run.pause")}
        >
          Pause
        </button>
        <button
          type="button"
          disabled={replay || sending || run.status !== "PAUSED"}
          onClick={() => request("run.resume")}
        >
          Resume
        </button>
        <button
          type="button"
          disabled={replay || sending || !active}
          onClick={() => request("run.stop")}
        >
          Stop
        </button>
        <button type="button" disabled title="Geplant mit F-13.05">
          Export
        </button>
        <button type="button" disabled title="Geplant mit F-11.14">
          Run vergleichen
        </button>
        {sending && <span>Warte auf Bestätigung …</span>}
      </div>
      {confirming !== null && !replay && (
        <ConfirmDialog
          text={confirmationText({ kind: "command", type: confirming }) ?? ""}
          confirmLabel="Run stoppen"
          onConfirm={() => void send(confirming)}
          onCancel={() => setConfirming(null)}
        />
      )}
      {commandError && <p role="alert">{commandError}</p>}
      {limits && (
        <BudgetControl
          runId={run.run_id}
          limits={limits}
          stateVersion={run.state_version}
          disabled={replay || sending || !active}
          fetchFn={fetchFn}
          onChanged={reload}
        />
      )}
    </header>
  );
}
