import { useState, type FormEvent } from "react";
import { getRun, sendCommand, type CommandType } from "../api";
import type { AgentExecution } from "../agents";
import { confirmationText } from "../confirmation";
import { ConfirmDialog } from "./ConfirmDialog";
import { errorText } from "../errorText";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";

type Mode = "follow_up" | "attempt" | "hint" | "retry";

const MODE_LABEL: Record<Mode, string> = {
  follow_up: "Folgeanweisung",
  attempt: "Neuer Versuch",
  hint: "Hinweis",
  retry: "Erneut versuchen",
};

const ACTIVE = new Set(["RUNNING", "PAUSED"]);
const ENDED_BADLY = new Set(["FAILED", "CANCELLED"]);

/**
 * Actions on one agent execution in its card (UI §10.1; F-18.06): stop it after a confirmation,
 * send a follow-up instruction, start a new attempt with another model profile, strategy or time
 * budget, add a hint, or retry a failed or cancelled execution with changed context. Every action
 * is a Control API command (`agent.stop`, `agent.follow_up`, `hint.add`) sent with the current
 * `state_version`; the card changes only through the events that follow the acknowledgement
 * (UI §10.2), so nothing here alters the history of the execution.
 */
export function AgentActions({
  runId,
  execution: e,
  fetchFn = fetch,
}: {
  runId: string;
  execution: AgentExecution;
  fetchFn?: typeof fetch;
}) {
  const [mode, setMode] = useState<Mode | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [confirming, setConfirming] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const active = ACTIVE.has(e.status);

  async function send(
    type: CommandType,
    parameters: Record<string, unknown>,
    doneText: string,
  ) {
    setSending(true);
    setError(null);
    setDone(null);
    try {
      const { state_version } = await getRun(runId, fetchFn);
      await sendCommand(
        runId,
        type,
        state_version,
        parameters,
        fetchFn,
        crypto.randomUUID(),
        { agent_id: e.agentId },
      );
      setMode(null);
      setFields({});
      setDone(doneText);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  }

  const text = (name: string) => fields[name]?.trim() ?? "";

  /** Parameters of the open form, or an error text if it is incomplete. */
  function parameters(): Record<string, unknown> | string {
    if (mode === "hint")
      return text("text") === ""
        ? "Hinweistext fehlt."
        : { text: text("text") };
    const result: Record<string, unknown> = { execution_id: e.executionId };
    for (const name of ["instruction", "model_profile", "strategy"]) {
      if (text(name) !== "") result[name] = text(name);
    }
    if (text("max_runtime_seconds") !== "") {
      const seconds = Number(text("max_runtime_seconds"));
      if (!Number.isFinite(seconds) || seconds <= 0)
        return "Zeitbudget muss eine positive Zahl sein.";
      result.max_runtime_seconds = seconds;
    }
    if (Object.keys(result).length === 1)
      return mode === "follow_up"
        ? "Anweisung fehlt."
        : "Mindestens eine Änderung angeben.";
    return result;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const result = parameters();
    if (typeof result === "string") {
      setError(result);
      return;
    }
    if (mode === "hint") void send("hint.add", result, "Hinweis gespeichert.");
    else void send("agent.follow_up", result, "Neue Ausführung angefordert.");
  }

  const input = (name: string, label: string, type = "text") => (
    <Field key={name} label={<>{label}</>}>
      <input
        type={type}
        value={fields[name] ?? ""}
        disabled={sending}
        onChange={(ev) => setFields({ ...fields, [name]: ev.target.value })}
      />
    </Field>
  );

  const modes: Mode[] = ["follow_up", "attempt", "hint"];
  if (ENDED_BADLY.has(e.status)) modes.push("retry");

  return (
    <section className="agent-actions" aria-label={`Aktionen für ${e.agentId}`}>
      <div className="agent-actions-bar">
        <Button
          disabled={!active || sending}
          onClick={() =>
            setConfirming(
              confirmationText({ kind: "command", type: "agent.stop" }),
            )
          }
        >
          Agent stoppen
        </Button>
        {modes.map((m) => (
          <Button
            key={m}
            aria-pressed={mode === m}
            disabled={sending}
            onClick={() => {
              setMode(mode === m ? null : m);
              setFields({});
              setError(null);
            }}
          >
            {MODE_LABEL[m]}
          </Button>
        ))}
      </div>
      {mode !== null && (
        <form aria-label={MODE_LABEL[mode]} onSubmit={submit}>
          {mode === "follow_up" && input("instruction", "Anweisung")}
          {mode === "hint" && input("text", "Hinweistext")}
          {(mode === "attempt" || mode === "retry") && (
            <>
              {mode === "retry" && input("instruction", "Geänderter Kontext")}
              {input("model_profile", "Modellprofil")}
              {input("strategy", "Strategie")}
              {input("max_runtime_seconds", "Zeitbudget (s)", "number")}
            </>
          )}
          <Button type="submit" disabled={sending}>
            Senden
          </Button>
        </form>
      )}
      {sending && <span>Warte auf Bestätigung …</span>}
      {done && <p role="status">{done}</p>}
      {error && <ErrorState>{error}</ErrorState>}
      {confirming && (
        <ConfirmDialog
          text={confirming}
          confirmLabel="Agent stoppen"
          onConfirm={() => {
            setConfirming(null);
            void send(
              "agent.stop",
              { execution_id: e.executionId, confirm: true },
              "Stopp angefordert.",
            );
          }}
          onCancel={() => setConfirming(null)}
        />
      )}
    </section>
  );
}
