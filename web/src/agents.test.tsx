import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { agentTree, foldAgents } from "./agents";
import { AgentExplorer, AgentExplorerView } from "./components/AgentExplorer";

const RUN = "run-1";
let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
  agentId: string | null = null,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: `2026-11-29T12:00:${String(sequence).padStart(2, "0")}Z`,
    type,
    schema_version: 1,
    run_id: RUN,
    trace_id: "t",
    payload,
    agent_id: agentId,
  };
}

function started(agent: string, task: string, parent?: string): EventEnvelope {
  return envelope(
    "agent.started",
    {
      agent_id: agent,
      agent_version: "1",
      execution_id: `x-${agent}`,
      task_id: task,
      parent_task_id: parent ?? null,
    },
    agent,
  );
}

function row(agent: string) {
  const el = document.querySelector(`[data-execution="x-${agent}"]`);
  if (!(el instanceof HTMLElement)) throw new Error(`no row for ${agent}`);
  return el;
}

afterEach(() => {
  cleanup();
  sequence = 0;
});

describe("agent hierarchy", () => {
  it("places a delegated task below its parent", () => {
    const rows = agentTree(
      foldAgents([
        started("planner", "T1"),
        started("tactic", "T2", "T1"),
        started("verifier", "T3", "T2"),
        started("other", "T4", "unknown"),
      ]),
    );
    expect(rows.map((r) => [r.execution.agentId, r.depth])).toEqual([
      ["planner", 0],
      ["tactic", 1],
      ["verifier", 2],
      ["other", 0],
    ]);
  });

  it("shows hierarchy, status and current task", () => {
    render(
      <AgentExplorerView
        events={[started("planner", "T1"), started("tactic", "T2", "T1")]}
      />,
    );
    const tactic = within(row("tactic"));
    expect(tactic.getByText("Aktiv")).toBeDefined();
    expect(tactic.getByText("T2")).toBeDefined();
    expect(row("tactic").querySelectorAll(".agent-indent")).toHaveLength(1);
    expect(row("planner").querySelectorAll(".agent-indent")).toHaveLength(0);
  });

  it("shows a crashed agent with error status and last known activity", () => {
    render(
      <AgentExplorerView
        events={[
          started("tactic", "T1"),
          envelope("proof.step.proposed", { tactic: "simp" }, "tactic"),
          envelope(
            "agent.status.changed",
            {
              agent_id: "tactic",
              execution_id: "x-tactic",
              status: "FAILED",
              reason: "RuntimeError: model unreachable",
            },
            "tactic",
          ),
        ]}
      />,
    );
    const tactic = within(row("tactic"));
    expect(row("tactic").dataset.status).toBe("FAILED");
    expect(tactic.getByText("Fehler")).toBeDefined();
    expect(tactic.getByRole("alert").textContent).toContain(
      "model unreachable",
    );
    expect(
      tactic.getByText("Letzte bekannte Aktivität: Taktikkandidat: simp"),
    ).toBeDefined();
  });

  it("marks finished agents and ignores malformed events", () => {
    const agents = foldAgents([
      started("a", "T1"),
      envelope("agent.status.changed", {
        execution_id: "x-a",
        status: "FINISHED",
      }),
      envelope("agent.status.changed", { execution_id: "x-a", status: "?" }),
      envelope("agent.started", { agent_id: "b" }),
    ]);
    expect(agents.map((a) => [a.agentId, a.status])).toEqual([
      ["a", "FINISHED"],
    ]);
  });

  it("renders only a window of many agents", () => {
    render(
      <AgentExplorerView
        events={Array.from({ length: 2000 }, (_, i) =>
          started(`agent-${i}`, `T${i}`),
        )}
      />,
    );
    expect(screen.getAllByRole("listitem").length).toBeLessThan(50);
  });
});

describe("live agent list", () => {
  it("shows an agent as active after agent.started without reloading", async () => {
    const stored = [envelope("run.created", { title: "Odd Sum" })];
    const live = started("tactic", "T1");
    let streamed = false;
    let loads = 0;
    const fetchFn: typeof fetch = async (input) => {
      const url = new URL(String(input), "http://x");
      if (url.pathname.endsWith("/stream")) {
        if (streamed) return new Promise<Response>(() => {});
        streamed = true;
        return new Response(
          `id: ${live.sequence}\nevent: ${live.type}\ndata: ${JSON.stringify(live)}\n\n`,
        );
      }
      loads += 1;
      const after = Number(url.searchParams.get("after"));
      return new Response(
        JSON.stringify(stored.filter((e) => e.sequence > after)),
      );
    };
    render(<AgentExplorer runId={RUN} fetchFn={fetchFn} retryMs={60_000} />);
    expect(await screen.findByText("Aktiv")).toBeDefined();
    expect(screen.getByText("tactic")).toBeDefined();
    expect(loads).toBe(1);
  });
});
