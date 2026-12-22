import {
  AGENT_STATUS_LABEL,
  durationSeconds,
  type AgentExecution,
} from "../agents";
import { Panel } from "./ui/Panel";

/** Display names of the workflow B steps (ARCH §7.2): the work phase on the card. */
const WORKFLOW_STEP_LABEL: Readonly<Record<string, string>> = {
  FETCH_METHODS: "Methoden abrufen",
  FIND_LEMMAS: "Lemmata suchen",
  RUN_STRATEGIES: "Strategien ausführen",
  RECORD_PROGRESS: "Fortschritt festhalten",
  REPAIR: "Reparieren",
  CHECK_REUSE: "Wiederverwendung prüfen",
};

const time = (timestamp: string) => {
  const date = new Date(timestamp);
  return Number.isNaN(date.getTime())
    ? timestamp
    : date.toLocaleTimeString("de-DE");
};

const unknown = "unbekannt";

function inferenceText(inference: AgentExecution["inference"]): string {
  if (inference === null) return unknown;
  const parts = Object.entries(inference).map(
    ([key, value]) =>
      `${key} ${typeof value === "string" ? value : JSON.stringify(value)}`,
  );
  return parts.length > 0 ? parts.join(", ") : unknown;
}

/**
 * Card of one agent execution with the eight details of UI §5.2 (F-18.02). Created and formally
 * verified subgoals are counted separately; a goal counts as verified only through a checked
 * step with a verification result.
 */
export function AgentCard({
  execution: e,
  now = Date.now(),
}: {
  execution: AgentExecution;
  now?: number;
}) {
  const duration = durationSeconds(e, now);
  const last = e.lastToolCall;
  const lastText =
    last === null
      ? "keiner"
      : `${last.tool} um ${time(last.timestamp)} (${
          last.ok === null
            ? "läuft"
            : last.ok
              ? "abgeschlossen"
              : "fehlgeschlagen"
        })`;
  const phase =
    e.workflowStep === null
      ? unknown
      : (WORKFLOW_STEP_LABEL[e.workflowStep] ?? e.workflowStep);
  const open = e.openToolCalls.map((c) => c.tool).join(", ");
  return (
    <Panel
      className="agent-card"
      label={`Agentenkarte ${e.agentId}`}
      title={
        <>
          {e.agentId}
          {e.agentVersion && ` · v${e.agentVersion}`}
        </>
      }
      level={4}
    >
      <dl>
        <dt>Agent und Rolle</dt>
        <dd>
          {e.agentId} · {e.role ?? unknown}
        </dd>
        <dt>Aufgabe und Ziel</dt>
        <dd>
          {e.taskId ?? "keine Aufgabe"}
          {e.goal && (
            <>
              {" · "}
              <code>{e.goal}</code>
            </>
          )}
        </dd>
        <dt>Modell und Inferenz</dt>
        <dd>
          {e.model ?? "kein Modell"} · {inferenceText(e.inference)}
        </dd>
        <dt>Status und Start</dt>
        <dd>
          {AGENT_STATUS_LABEL[e.status]} · seit {time(e.startedAt)}
        </dd>
        <dt>Tokens, Dauer, Ressourcen</dt>
        <dd>
          {e.tokensUsed === null
            ? "Tokens nicht gemeldet"
            : `${e.tokensUsed} Tokens`}
          {" · "}
          {duration === null ? "Dauer unbekannt" : `${duration} s`}
          {" · "}
          {e.toolCalls} Toolaufrufe
        </dd>
        <dt>Letzter Toolaufruf</dt>
        <dd>{lastText}</dd>
        <dt>Teilziele</dt>
        <dd>
          <span data-count="created">{e.goalsCreated.length} erzeugt</span>
          {" · "}
          <span data-count="verified">
            {e.goalsVerified.length} formal verifiziert
          </span>
        </dd>
        <dt>Arbeitsphase und offene Toolergebnisse</dt>
        <dd>
          {phase} ·{" "}
          {open === "" ? "keine offenen Toolergebnisse" : `offen: ${open}`}
        </dd>
      </dl>
    </Panel>
  );
}
