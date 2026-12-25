import type { CommandTarget, CommandType } from "./api";
import type { GraphNode } from "./proofGraph";

/**
 * Context menu of a proof graph node (UI §4.4, §10.1; F-16.07). Every entry is either a
 * command for the control API or a detail view in the inspector. The menu has no way to set
 * a verification status: only the verification backend does that.
 */

/** Detail views of the inspector a node menu can open. */
export type DetailSection =
  | "tactic-log"
  | "proof-state"
  | "lean-code"
  | "sources"
  | "axioms";

/** Menu label and the `aria-label` of the inspector section that holds the detail. */
export const DETAIL_SECTION: Record<
  DetailSection,
  { readonly label: string; readonly inspector: string }
> = {
  "tactic-log": { label: "Tactic-Log", inspector: "Verifikation" },
  "proof-state": { label: "Proof State", inspector: "Proof State Diff" },
  "lean-code": { label: "Lean-Code", inspector: "Verifikation" },
  sources: { label: "Quellen", inspector: "Lemmata und Provenienz" },
  axioms: { label: "Axiome", inspector: "Verifikation" },
};

/** Which field of the investigation form the entry is about. */
export type InvestigationPreset = "strategy" | "exploration" | "agent";

export type MenuAction =
  | {
      readonly kind: "prioritize";
      readonly branchId: string;
      readonly priority: "HIGH" | "LOW";
    }
  | {
      readonly kind: "investigate";
      readonly branchId: string;
      readonly preset: InvestigationPreset;
    }
  | {
      readonly kind: "detail";
      readonly nodeId: string;
      readonly section: DetailSection;
    };

export interface MenuEntry {
  readonly id: string;
  readonly label: string;
  readonly action: MenuAction;
}

/** Strategy the exploration entry fills in; the user can change it before sending. */
export const EXPLORATION_STRATEGY = "exploration";

/**
 * The search branch of a node: goals are branches, an expansion belongs to the goal it
 * expands, and a counterexample belongs to no branch (search_agent.py, F-20.03).
 */
export function branchOf(node: GraphNode): string | null {
  if (node.kind === "GOAL") return node.id;
  if (node.kind === "EXPANSION") return node.parent;
  return null;
}

/** Menu entries of a node; with `commands` false (replay) only the detail views remain. */
export function nodeMenu(node: GraphNode, commands = true): MenuEntry[] {
  const entries: MenuEntry[] = [];
  const branchId = branchOf(node);
  if (commands && branchId !== null) {
    entries.push(
      {
        id: "strategy",
        label: "Neue Strategie",
        action: { kind: "investigate", branchId, preset: "strategy" },
      },
      {
        id: "priority-up",
        label: "Priorität erhöhen",
        action: { kind: "prioritize", branchId, priority: "HIGH" },
      },
      {
        id: "priority-down",
        label: "Priorität senken",
        action: { kind: "prioritize", branchId, priority: "LOW" },
      },
      {
        id: "agent",
        label: "Agent zuweisen",
        action: { kind: "investigate", branchId, preset: "agent" },
      },
      {
        id: "exploration",
        label: "Neue Exploration",
        action: { kind: "investigate", branchId, preset: "exploration" },
      },
    );
  }
  for (const section of Object.keys(DETAIL_SECTION) as DetailSection[])
    entries.push({
      id: section,
      label: DETAIL_SECTION[section].label,
      action: { kind: "detail", nodeId: node.id, section },
    });
  return entries;
}

/** Fields of the investigation form (`branch.investigate`, F-20.04). */
export interface InvestigationForm {
  readonly strategy: string;
  readonly model_profile: string;
  readonly max_runtime_seconds: string;
  readonly reason: string;
}

export interface MenuCommand {
  readonly type: CommandType;
  readonly parameters: Record<string, unknown>;
  readonly target: CommandTarget;
}

/**
 * The command an entry sends, or an error text for an incomplete form. Detail entries send
 * nothing and return `null`.
 */
export function menuCommand(
  action: MenuAction,
  form?: InvestigationForm,
): MenuCommand | string | null {
  if (action.kind === "detail") return null;
  if (action.kind === "prioritize")
    return {
      type: "branch.prioritize",
      parameters: { priority: action.priority },
      target: { branch_id: action.branchId },
    };
  const strategy = form?.strategy.trim() ?? "";
  const profile = form?.model_profile.trim() ?? "";
  const seconds = Number(form?.max_runtime_seconds.trim() ?? "");
  if (strategy === "") return "Strategie fehlt.";
  if (profile === "") return "Modellprofil fehlt.";
  if (!Number.isFinite(seconds) || seconds <= 0)
    return "Zeitbudget muss eine positive Zahl sein.";
  const parameters: Record<string, unknown> = {
    strategy,
    model_profile: profile,
    max_runtime_seconds: seconds,
  };
  const reason = form?.reason.trim() ?? "";
  if (reason !== "") parameters.reason = reason;
  return {
    type: "branch.investigate",
    parameters,
    target: { branch_id: action.branchId, proof_node_id: action.branchId },
  };
}
