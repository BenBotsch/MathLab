import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { agentHistory } from "./agentInspector";
import type { EventEnvelope } from "./api";
import { AgentExplorerView } from "./components/AgentExplorer";

let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: `2026-11-29T12:00:${String(sequence).padStart(2, "0")}Z`,
    type,
    schema_version: 1,
    run_id: "run-1",
    trace_id: "t",
    payload,
  };
}

function events(): EventEnvelope[] {
  sequence = 0;
  return [
    envelope("agent.started", {
      agent_id: "planner",
      agent_version: "1",
      execution_id: "ex1",
      task_id: "t1",
      role: "PLANNER",
    }),
    envelope("agent.started", {
      agent_id: "prover",
      agent_version: "1",
      execution_id: "ex2",
      task_id: "t2",
      parent_task_id: "t1",
    }),
    envelope("agent.tool.called", {
      agent_id: "planner",
      execution_id: "ex1",
      call_id: "c1",
      tool: "lemma_search",
      parameters: { query: "add_comm" },
    }),
    envelope("agent.tool.finished", {
      agent_id: "planner",
      execution_id: "ex1",
      call_id: "c1",
      tool: "lemma_search",
      ok: false,
    }),
    envelope("resource.used", {
      agent_id: "planner",
      execution_id: "ex1",
      kind: "LEMMA",
      reference: "Nat.add_comm",
    }),
    envelope("agent.status.changed", {
      agent_id: "planner",
      execution_id: "ex1",
      status: "FAILED",
      reason: "timeout",
    }),
    envelope("agent.status.changed", {
      agent_id: "planner",
      execution_id: "ex1",
      status: "RUNNING",
    }),
    envelope("agent.result.reported", {
      message: {
        task_id: "t1",
        agent: "planner",
        status: "PARTIAL",
        method: "induction",
        remaining_goals: 1,
        recommended_next_action: "split cases",
      },
      downgraded_parts: ["base"],
    }),
    envelope("agent.result.reported", {
      message: {
        task_id: "t2",
        agent: "prover",
        status: "FAILED",
        method: "simp",
      },
    }),
  ];
}

afterEach(cleanup);

describe("agentHistory", () => {
  it("collects subtasks, tool calls, errors, resources, results and retries", () => {
    const h = agentHistory(events(), "ex1");
    expect(h.entries.map((e) => [e.kind, e.text, e.error])).toEqual([
      ["SUBTASK", "t2 an prover", false],
      ["TOOL", "lemma_search (query=add_comm)", false],
      ["TOOL_RESULT", "lemma_search fehlgeschlagen", true],
      ["STATUS", "Fehlgeschlagen: timeout", true],
      ["STATUS", "Läuft", false],
    ]);
    expect(h.resources).toEqual([{ kind: "LEMMA", reference: "Nat.add_comm" }]);
    expect(h.results).toHaveLength(1);
    expect(h.results[0]).toMatchObject({
      method: "induction",
      nextAction: "split cases",
      downgraded: ["base"],
    });
    expect(h.retries).toBe(1);
  });
});

describe("AgentInspector", () => {
  it("is labelled as structured outputs, not as a thought record", () => {
    render(<AgentExplorerView events={events()} />);
    fireEvent.click(screen.getByRole("button", { name: "planner" }));
    const section = screen.getByRole("region", {
      name: "Strukturierte Ausgaben",
    });
    expect(
      within(section).getByRole("heading", { name: "Strukturierte Ausgaben" }),
    ).toBeTruthy();
    expect(section.textContent).toContain("kein Mitschnitt interner Gedanken");
    expect(section.textContent).not.toMatch(
      /Gedankenkette|Gedankenmitschnitt|denkt/,
    );
    expect(within(section).getByText("Nat.add_comm")).toBeTruthy();
    expect(within(section).getByText(/split cases/)).toBeTruthy();
  });
});

describe("Toolrechte (F-17.13)", () => {
  const GRANTS = [
    { tool: "lean.verify", parameters: { kind: ["LEMMA", "STEP"] } },
    { tool: "model.complete", parameters: {} },
  ];

  function withGrants(): EventEnvelope[] {
    const list = events();
    list[0]!.payload = { ...list[0]!.payload, tool_grants: GRANTS };
    return list;
  }

  function rights(list: EventEnvelope[], agent: string): string {
    render(<AgentExplorerView events={list} />);
    fireEvent.click(screen.getByRole("button", { name: agent }));
    const dt = screen.getByText("Toolrechte", { selector: "dt" });
    return dt.nextElementSibling!.textContent ?? "";
  }

  it("shows the rights from the start event of the same execution", () => {
    const list = withGrants();
    expect(agentHistory(list, "ex1").toolGrants).toEqual(GRANTS);
    expect(agentHistory(list, "ex2").toolGrants).toBeNull();
    expect(rights(list, "planner")).toBe(
      "lean.verify (kind ∈ {LEMMA, STEP})model.complete",
    );
  });

  it("keeps not recorded for an execution without rights", () => {
    expect(rights(withGrants(), "prover")).toBe("nicht erfasst");
  });
});
