import { useState } from "react";
import { getRun, sendCommand, type EventEnvelope } from "../api";
import {
  openEscalations,
  REASON_LABEL,
  type OpenEscalation,
} from "../escalations";
import { useRunEvents } from "../useRunEvents";
import { errorText } from "../errorText";

/** Answer form of one escalation; the task disappears only with the resolution event. */
function EscalationAnswer({
  runId,
  escalation,
  fetchFn,
}: {
  runId: string;
  escalation: OpenEscalation;
  fetchFn: typeof fetch;
}) {
  const [text, setText] = useState("");
  const [state, setState] = useState<
    { kind: "idle" | "sending" | "sent" } | { kind: "failed"; message: string }
  >({ kind: "idle" });
  const submit = async () => {
    setState({ kind: "sending" });
    try {
      const { state_version } = await getRun(runId, fetchFn);
      await sendCommand(
        runId,
        "escalation.resolve",
        state_version,
        { escalation_id: escalation.escalationId, resolution: text.trim() },
        fetchFn,
      );
      setState({ kind: "sent" });
    } catch (err) {
      setState({ kind: "failed", message: errorText(err) });
    }
  };
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <label>
        Antwort
        <textarea value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <button
        type="submit"
        disabled={state.kind === "sending" || text.trim() === ""}
      >
        Antworten
      </button>
      {state.kind === "sending" && <span> Warte auf Bestätigung …</span>}
      {state.kind === "sent" && (
        <span role="status"> Antwort gesendet, warte auf Freigabe.</span>
      )}
      {state.kind === "failed" && <span role="alert"> {state.message}</span>}
    </form>
  );
}

/** Open escalations of a run as tasks (F-20.16); the blocked branch waits until answered. */
export function EscalationTasksView({
  runId,
  events,
  fetchFn = fetch,
  onSelectNode,
}: {
  runId: string;
  events: readonly EventEnvelope[];
  fetchFn?: typeof fetch;
  onSelectNode?: ((nodeId: string) => void) | undefined;
}) {
  const open = openEscalations(events);
  if (open.length === 0) return null;
  return (
    <section aria-label="Offene Eskalationen">
      <h2>Offene Eskalationen ({open.length})</h2>
      <ul>
        {open.map((e) => (
          <li key={e.escalationId}>
            <strong>{REASON_LABEL[e.reasonCode] ?? e.reasonCode}</strong>:{" "}
            {e.reason}{" "}
            <button type="button" onClick={() => onSelectNode?.(e.nodeId)}>
              Knoten <code>{e.nodeId}</code> zeigen
            </button>
            <span> Zweig wartet auf Antwort.</span>
            <EscalationAnswer runId={runId} escalation={e} fetchFn={fetchFn} />
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Loads the run's events and shows its open escalations. */
export function EscalationTasks({
  runId,
  fetchFn = fetch,
  onSelectNode,
}: {
  runId: string;
  fetchFn?: typeof fetch;
  onSelectNode?: ((nodeId: string) => void) | undefined;
}) {
  const state = useRunEvents(runId, fetchFn);
  if (state.kind !== "loaded") return null;
  return (
    <EscalationTasksView
      runId={runId}
      events={state.events}
      fetchFn={fetchFn}
      onSelectNode={onSelectNode}
    />
  );
}
