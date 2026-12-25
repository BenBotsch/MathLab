import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProofGraphMenu } from "./components/ProofGraphMenu";
import type { GraphNode, GraphNodeKind } from "./proofGraph";
import {
  DETAIL_SECTION,
  menuCommand,
  nodeMenu,
  type InvestigationForm,
} from "./proofGraphMenu";

afterEach(cleanup);

const node = (kind: GraphNodeKind, id = "g1", parent: string | null = null) =>
  ({
    id,
    kind,
    label: "n odd sum",
    parent,
    method: null,
    agent: null,
    updatedAt: "2026-01-01T00:00:00Z",
  }) satisfies GraphNode;

const FORM: InvestigationForm = {
  strategy: "induction",
  model_profile: "fake",
  max_runtime_seconds: "60",
  reason: "",
};

interface Sent {
  type: string;
  branch_id?: string;
  proof_node_id?: string;
  expected_state_version: number;
  parameters: Record<string, unknown>;
}

function server() {
  const sent: Sent[] = [];
  const fetchFn = (async (_url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      sent.push(JSON.parse(String(init.body)) as Sent);
      return new Response(JSON.stringify({ state_version: 8 }), {
        status: 200,
      });
    }
    return new Response(JSON.stringify({ state_version: 7 }), { status: 200 });
  }) as typeof fetch;
  return { sent, fetchFn };
}

describe("nodeMenu", () => {
  it("offers the commands and every detail view for a goal", () => {
    expect(nodeMenu(node("GOAL")).map((e) => e.label)).toEqual([
      "Neue Strategie",
      "Priorität erhöhen",
      "Priorität senken",
      "Agent zuweisen",
      "Neue Exploration",
      "Tactic-Log",
      "Proof State",
      "Lean-Code",
      "Quellen",
      "Axiome",
    ]);
  });

  it("addresses the expanded goal's branch from an expansion", () => {
    const entry = nodeMenu(node("EXPANSION", "x1", "g1"))[1]!;
    expect(menuCommand(entry.action)).toEqual({
      type: "branch.prioritize",
      parameters: { priority: "HIGH" },
      target: { branch_id: "g1" },
    });
  });

  it("offers only detail views for a counterexample and in replay", () => {
    const details = Object.values(DETAIL_SECTION).map((d) => d.label);
    expect(nodeMenu(node("COUNTEREXAMPLE")).map((e) => e.label)).toEqual(
      details,
    );
    expect(nodeMenu(node("GOAL"), false).map((e) => e.label)).toEqual(details);
  });

  it("has no entry that sets a verification status", () => {
    for (const kind of ["GOAL", "EXPANSION", "COUNTEREXAMPLE"] as const)
      for (const entry of nodeMenu(node(kind, "n1", "g1"))) {
        const command = menuCommand(entry.action, FORM);
        if (command === null) continue;
        expect(typeof command).not.toBe("string");
        const text = JSON.stringify(command);
        expect(text).not.toMatch(/verif|VERIFIED|status/i);
        expect(["branch.prioritize", "branch.investigate"]).toContain(
          typeof command === "string" ? "" : command.type,
        );
      }
  });

  it("rejects an incomplete investigation form", () => {
    const action = nodeMenu(node("GOAL"))[0]!.action;
    expect(menuCommand(action, { ...FORM, strategy: " " })).toBe(
      "Strategie fehlt.",
    );
    expect(menuCommand(action, { ...FORM, model_profile: "" })).toBe(
      "Modellprofil fehlt.",
    );
    expect(menuCommand(action, { ...FORM, max_runtime_seconds: "-1" })).toBe(
      "Zeitbudget muss eine positive Zahl sein.",
    );
  });
});

describe("ProofGraphMenu", () => {
  it("sends a priority change for the node's branch", async () => {
    const s = server();
    render(
      <ProofGraphMenu
        node={node("GOAL")}
        runId="r1"
        fetchFn={s.fetchFn}
        onClose={() => {}}
      />,
    );
    fireEvent.click(screen.getByRole("menuitem", { name: "Priorität senken" }));
    await screen.findByText("Priorität geändert.");
    expect(s.sent).toEqual([
      expect.objectContaining({
        type: "branch.prioritize",
        branch_id: "g1",
        expected_state_version: 7,
        parameters: { priority: "LOW" },
      }),
    ]);
  });

  it("starts a new exploration only after confirmation", async () => {
    const s = server();
    render(
      <ProofGraphMenu
        node={node("GOAL")}
        runId="r1"
        fetchFn={s.fetchFn}
        onClose={() => {}}
      />,
    );
    fireEvent.click(screen.getByRole("menuitem", { name: "Neue Exploration" }));
    expect(screen.getByLabelText("Strategie")).toHaveProperty(
      "value",
      "exploration",
    );
    fireEvent.change(screen.getByLabelText("Modellprofil"), {
      target: { value: "fake" },
    });
    fireEvent.change(screen.getByLabelText("Zeitbudget in Sekunden"), {
      target: { value: "30" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Senden" }));
    expect(s.sent).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Versuch starten" }));
    await screen.findByText("Neuer Versuch angefordert.");
    expect(s.sent).toEqual([
      expect.objectContaining({
        type: "branch.investigate",
        branch_id: "g1",
        proof_node_id: "g1",
        parameters: {
          strategy: "exploration",
          model_profile: "fake",
          max_runtime_seconds: 30,
        },
      }),
    ]);
  });

  it("opens a detail view in the inspector without a command", async () => {
    const s = server();
    const open = vi.fn();
    const close = vi.fn();
    render(
      <ProofGraphMenu
        node={node("GOAL")}
        runId={null}
        fetchFn={s.fetchFn}
        onOpenDetail={open}
        onClose={close}
      />,
    );
    expect(screen.queryByRole("menuitem", { name: "Neue Strategie" })).toBe(
      null,
    );
    fireEvent.click(screen.getByRole("menuitem", { name: "Axiome" }));
    await waitFor(() => expect(open).toHaveBeenCalledWith("g1", "axioms"));
    expect(close).toHaveBeenCalled();
    expect(s.sent).toEqual([]);
  });
});
