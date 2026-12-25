import type { CommandType } from "./api";

/**
 * Which client actions need an explicit confirmation (UI §10.2, §14.4, §18.3; F-20.09):
 * a run stop, a large budget increase and an action on several targets at once.
 */
export type ConfirmableAction =
  | { kind: "command"; type: CommandType }
  | { kind: "budget"; current: number; requested: number }
  | { kind: "bulk"; count: number };

/**
 * Budget increase factor from which a change counts as large. Assumption: the source names no
 * threshold; doubling the limit or more needs a confirmation.
 */
export const LARGE_BUDGET_FACTOR = 2;

/** The confirmation question of `action`, or `null` if it needs none. */
export function confirmationText(action: ConfirmableAction): string | null {
  switch (action.kind) {
    case "command":
      if (action.type === "run.stop")
        return "Run wirklich stoppen? Der Run endet als Cancelled und lässt sich nicht fortsetzen.";
      if (action.type === "agent.stop")
        return "Agent wirklich stoppen? Die Ausführung endet als Cancelled; der Run läuft weiter.";
      return null;
    case "budget":
      return action.requested >= action.current * LARGE_BUDGET_FACTOR &&
        action.requested > action.current
        ? `Budget wirklich von ${action.current} auf ${action.requested} erhöhen?`
        : null;
    case "bulk":
      return action.count > 1
        ? `Aktion wirklich auf ${action.count} Ziele anwenden?`
        : null;
  }
}
