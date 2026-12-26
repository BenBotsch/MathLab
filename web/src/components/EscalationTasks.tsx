import { useState } from "react";
import { getRun, sendCommand, type EventEnvelope } from "../api";
import { openEscalations, REASON_LABEL } from "../escalations";
import { useRunEvents } from "../useRunEvents";
import { errorText } from "../errorText";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";
import { Panel } from "./ui/Panel";

/** Answer form of one escalation; the task disappears only with the resolution event. */
function EscalationAnswer({
  runId,
  escalationId,
  fetchFn,
}: {
  runId: string;
  escalationId: string;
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
        { escalation_id: escalationId, resolution: text.trim() },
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
      <Field label="Antwort">
        <textarea value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      <Button
        type="submit"
        disabled={state.kind === "sending" || text.trim() === ""}
      >
        Antworten
      </Button>
      {state.kind === "sending" && <span> Warte auf Bestätigung …</span>}
      {state.kind === "sent" && (
        <span role="status"> Antwort gesendet, warte auf Freigabe.</span>
      )}
      {state.kind === "failed" && (
        <ErrorState inline> {state.message}</ErrorState>
      )}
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
    <Panel
      label="Offene Eskalationen"
      title={<>Offene Eskalationen ({open.length})</>}
      level={2}
    >
      <ul>
        {open.map(({ nodeId, ...e }) => (
          <li key={e.escalationId}>
            <strong>{REASON_LABEL[e.reasonCode] ?? e.reasonCode}</strong>:{" "}
            {e.reason}{" "}
            {nodeId === null ? (
              <span> Run wartet auf Antwort.</span>
            ) : (
              <>
                <Button onClick={() => onSelectNode?.(nodeId)}>
                  Knoten <code>{nodeId}</code> zeigen
                </Button>
                <span> Zweig wartet auf Antwort.</span>
              </>
            )}
            <EscalationAnswer
              runId={runId}
              escalationId={e.escalationId}
              fetchFn={fetchFn}
            />
          </li>
        ))}
      </ul>
    </Panel>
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
