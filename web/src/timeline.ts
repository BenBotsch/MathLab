import type { EventEnvelope } from "./api";
import { WITHDRAWN_SUFFIX } from "./revocation";
import { RUN_STATUS_LABEL, labelOf } from "./statusLabels";

/** Severity of a timeline entry; it selects the colour role and a text label. */
export type Severity = "info" | "success" | "warning" | "error";

export interface TimelineEntry {
  readonly severity: Severity;
  /** Short text of the event for people. */
  readonly text: string;
}

type Payload = Record<string, unknown>;

/** Payload value as text; missing values are empty. */
function str(value: unknown): string {
  if (value === undefined || value === null) return "";
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** ` (value)` or nothing, for optional details. */
function paren(value: unknown): string {
  const text = str(value);
  return text === "" ? "" : ` (${text})`;
}

/**
 * Display of the fifteen event types of UI §8.1 (F-19.01) and of the tool events of F-18.02.
 * Each §8.1 entry names the effect the table describes. Other event types fall back to their type name with severity `info`.
 */
export const EVENT_DISPLAY: Readonly<
  Record<string, (p: Payload) => TimelineEntry>
> = {
  "agent.started": (p) => ({
    severity: "info",
    text: `Agent ${str(p.agent_id)} gestartet${paren(p.task_id)}`,
  }),
  "hypothesis.created": (p) => ({
    severity: "info",
    text: `Neue Hypothese: ${str(p.statement)}`,
  }),
  "strategy.selected": (p) => ({
    severity: "info",
    text: `Methode gewählt: ${str(p.method)}`,
  }),
  "proof.branch.created": () => ({
    severity: "info",
    text: "Suchgraph verzweigt sich",
  }),
  "proof.goal.created": (p) => ({
    severity: "info",
    text: `Neues Ziel: ${str(p.goal)}`,
  }),
  "proof.step.proposed": (p) => ({
    severity: "info",
    text: `Taktikkandidat: ${str(p.tactic)}`,
  }),
  "proof.step.verified": () => ({
    severity: "success",
    text: "Schritt formal bestätigt",
  }),
  "proof.step.rejected": (p) => ({
    severity: "error",
    text: `Schritt abgelehnt${paren(p.failure_code)}: ${str(p.message)}`,
  }),
  "lemma.verified": () => ({
    severity: "success",
    text: "Lemma formal verifiziert",
  }),
  "symbolic.calculation.completed": (p) => ({
    severity: "info",
    text: `Symbolische Rechnung ${str(p.operation)}: ${str(p.expression)} → ${str(p.result)}`,
  }),
  "simulation.run.completed": (p) => ({
    severity: "info",
    text: `Simulation ${str(p.experiment)} abgeschlossen (Seed ${str(p.seed)})`,
  }),
  "simulation.sample.received": (p) => ({
    severity: "info",
    text: `Simulationsprobe ${str(p.sample_index)} empfangen`,
  }),
  "counterexample.found": (p) => ({
    severity: "warning",
    text: `Widerlegungswarnung: Gegenbeispiel gefunden${paren(p.description)}`,
  }),
  "budget.updated": (p) => ({
    severity: "info",
    text: `Budget: ${str(p.model_calls_used)} Modellaufrufe, ${str(p.runtime_seconds_used)} s`,
  }),
  "run.paused": (p) => ({
    severity: "warning",
    text: `Run pausiert${paren(p.reason)}`,
  }),
  "run.completed": (p) => ({
    severity: p.final_status === "COMPLETED" ? "success" : "error",
    text: `Run beendet: ${labelOf(RUN_STATUS_LABEL, str(p.final_status))}${paren(p.stop_reason)}`,
  }),
  "proof.verification.revoked": (p) => ({
    severity: "warning",
    text: `Prüfergebnis zurückgenommen: ${str(p.reason)}`,
  }),
  // Tool calls of the agent card (F-18.02), beyond the fifteen types of UI §8.1.
  "agent.tool.called": (p) => ({
    severity: "info",
    text: `Toolaufruf ${str(p.tool)}`,
  }),
  "agent.tool.finished": (p) => ({
    severity: p.ok === true ? "info" : "error",
    text: `Tool ${str(p.tool)} ${p.ok === true ? "abgeschlossen" : "fehlgeschlagen"}`,
  }),
};

export const SEVERITY_LABEL: Readonly<Record<Severity, string>> = {
  info: "Info",
  success: "Erfolg",
  warning: "Warnung",
  error: "Fehler",
};

/** Display of one event; unknown types show their type name. */
export function describeEvent(event: EventEnvelope): TimelineEntry {
  if (event.type.endsWith(WITHDRAWN_SUFFIX)) {
    const type = event.type.slice(0, -WITHDRAWN_SUFFIX.length);
    const { text } = describeEvent({ ...event, type });
    return { severity: "warning", text: `Zurückgenommen: ${text}` };
  }
  const display = EVENT_DISPLAY[event.type];
  return display
    ? display(event.payload)
    : { severity: "info", text: event.type };
}

/** Events in chronological order: by timestamp, then by sequence. */
export function chronological(
  events: readonly EventEnvelope[],
): EventEnvelope[] {
  return [...events].sort(
    (a, b) => a.timestamp.localeCompare(b.timestamp) || a.sequence - b.sequence,
  );
}

/**
 * Proof node each event refers to, keyed by `event_id` (UI §8.3; F-19.04). The envelope's
 * `proof_node_id` wins; otherwise the payload names the node, and events of a step
 * (`proof.step.accepted`, `.verified`, `.rejected`) inherit the node of `proof.step.proposed`.
 */
export function eventNodes(
  events: readonly EventEnvelope[],
): Map<string, string> {
  const stepNodes = new Map<string, string>();
  const nodes = new Map<string, string>();
  const field = (payload: Record<string, unknown>, key: string) =>
    typeof payload[key] === "string" ? (payload[key] as string) : null;
  for (const event of events) {
    const { payload } = event;
    const step = field(payload, "step_id");
    const node =
      event.proof_node_id ??
      field(payload, "proof_node_id") ??
      field(payload, "expansion_id") ??
      field(payload, "target_node_id") ??
      field(payload, "goal_node_id") ??
      (step === null ? null : (stepNodes.get(step) ?? null));
    if (node === null) continue;
    nodes.set(event.event_id, node);
    if (step !== null && !stepNodes.has(step)) stepNodes.set(step, node);
  }
  return nodes;
}
