import type { EventEnvelope } from "./api";

/** Open question of an agent to a person (F-20.11, F-20.16). */
export interface OpenEscalation {
  escalationId: string;
  /** `null` if the question is about the reading of a problem text, not about a proof node. */
  nodeId: string | null;
  reasonCode: string;
  reason: string;
  agentId: string | null;
  sequence: number;
}

/** Labels of the reason codes of `human.escalation.requested`. */
export const REASON_LABEL: Readonly<Record<string, string>> = {
  AMBIGUOUS_FORMALIZATION: "Mehrdeutige Formalisierung",
  DIVERGENT_FORMALIZATIONS: "Abweichende Formalisierungen",
  OTHER: "Sonstiges",
};

/**
 * Escalations that are requested and not yet resolved, in request order. Only the event
 * `human.escalation.resolved` closes a task, never the acknowledgement of a command (UI §10.2).
 */
export function openEscalations(
  events: readonly EventEnvelope[],
): OpenEscalation[] {
  const open = new Map<string, OpenEscalation>();
  // A problem intake asks about its canonical form; there is no proof node to show (F-22.10).
  const forms = new Set<string>();
  for (const event of events) {
    const p = event.payload;
    if (event.type === "problem.canonicalized") {
      forms.add(String(p.canonical_form_id));
    } else if (event.type === "human.escalation.requested") {
      const id = String(p.escalation_id);
      open.set(id, {
        escalationId: id,
        nodeId: forms.has(String(p.proof_node_id))
          ? null
          : String(p.proof_node_id),
        reasonCode: String(p.reason_code),
        reason: String(p.reason ?? ""),
        agentId: typeof p.agent_id === "string" ? p.agent_id : null,
        sequence: event.sequence,
      });
    } else if (event.type === "human.escalation.resolved") {
      open.delete(String(p.escalation_id));
    }
  }
  return [...open.values()];
}
