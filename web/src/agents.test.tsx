import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { agentTree, durationSeconds, foldAgents } from "./agents";
import { AgentCard } from "./components/AgentCard";
import { AgentExplorer, AgentExplorerView } from "./components/AgentExplorer";

const RUN = "run-1";
let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
  agentId: string | null = null,
  proofNodeId: string | null = null,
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
    proof_node_id: proofNodeId,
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

function only(events: EventEnvelope[]) {
  const [execution, ...rest] = foldAgents(events);
  if (!execution || rest.length > 0) throw new Error("expected one execution");
  return execution;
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
    expect(tactic.getByText("Läuft")).toBeDefined();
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
    expect(tactic.getByText("Fehlgeschlagen")).toBeDefined();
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

/** A tactic agent with model, two goals of which the checker verified one, and an open call. */
function cardEvents(): EventEnvelope[] {
  const tool = (type: string, call: string, extra = {}) =>
    envelope(
      type,
      {
        agent_id: "tactic",
        execution_id: "x-tactic",
        call_id: call,
        tool: call === "c1" ? "model.complete" : "lean.verify",
        ...extra,
      },
      "tactic",
    );
  return [
    envelope(
      "agent.started",
      {
        agent_id: "tactic",
        agent_version: "2",
        execution_id: "x-tactic",
        task_id: "T1",
        workflow_step: "RUN_STRATEGIES",
        role: "TACTIC_GENERATOR",
        goal: "n + n = 2 * n",
        model: "claude-test",
        inference: { prompt_version: "p1", temperature: 0.2 },
      },
      "tactic",
    ),
    envelope(
      "proof.goal.created",
      { proof_node_id: "g1", goal: "a" },
      "tactic",
    ),
    envelope(
      "proof.goal.created",
      { proof_node_id: "g2", goal: "b" },
      "tactic",
    ),
    tool("agent.tool.called", "c1"),
    tool("agent.tool.finished", "c1", { ok: true, tokens_used: 420 }),
    envelope(
      "proof.step.proposed",
      { step_id: "s1", tactic: "simp" },
      "tactic",
      "g1",
    ),
    envelope(
      "proof.step.proposed",
      { step_id: "s2", tactic: "ring" },
      "tactic",
      "g2",
    ),
    // Verified with a checker result: counts. Without one: does not count.
    envelope("proof.step.verified", {
      step_id: "s1",
      verification_result_id: "r1",
    }),
    envelope("proof.step.verified", { step_id: "s2" }),
    tool("agent.tool.called", "c2"),
  ];
}

describe("agent card", () => {
  it("shows the eight details of UI §5.2", () => {
    const execution = only(cardEvents());
    render(
      <AgentCard
        execution={execution}
        now={Date.parse("2026-11-29T12:01:01Z")}
      />,
    );
    const card = within(screen.getByRole("region", { name: /Agentenkarte/ }));
    const detail = (term: string) =>
      card.getByText(term).nextElementSibling?.textContent ?? "";
    expect(detail("Agent und Rolle")).toBe("tactic · TACTIC_GENERATOR");
    expect(detail("Aufgabe und Ziel")).toBe("T1 · n + n = 2 * n");
    expect(detail("Modell und Inferenz")).toBe(
      "claude-test · prompt_version p1, temperature 0.2",
    );
    expect(detail("Status und Start")).toMatch(/^Läuft · seit /);
    expect(detail("Tokens, Dauer, Ressourcen")).toBe(
      "420 Tokens · 60 s · 2 Toolaufrufe",
    );
    expect(detail("Letzter Toolaufruf")).toMatch(
      /^lean\.verify um .* \(läuft\)$/,
    );
    expect(detail("Arbeitsphase und offene Toolergebnisse")).toBe(
      "Strategien ausführen · offen: lean.verify",
    );
    expect(detail("Teilziele")).toBe("2 erzeugt · 1 formal verifiziert");
  });

  it("counts created and verified subgoals separately", () => {
    const execution = only(cardEvents());
    expect(execution.goalsCreated).toEqual(["g1", "g2"]);
    expect(execution.goalsVerified).toEqual(["g1"]);
  });

  it("stops the duration at the end of the execution", () => {
    const execution = only([
      ...cardEvents(),
      envelope(
        "agent.status.changed",
        { execution_id: "x-tactic", status: "FINISHED" },
        "tactic",
      ),
    ]);
    expect(durationSeconds(execution, Date.parse("2030-01-01T00:00:00Z"))).toBe(
      10,
    );
  });

  it("shows missing data as unknown instead of guessing", () => {
    const execution = only([started("old", "T1")]);
    render(<AgentCard execution={execution} />);
    expect(screen.getByText("kein Modell · unbekannt")).toBeDefined();
    expect(screen.getByText("keiner")).toBeDefined();
  });

  it("opens the card of a selected agent", () => {
    render(<AgentExplorerView events={cardEvents()} />);
    expect(screen.queryByRole("region", { name: /Agentenkarte/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "tactic" }));
    expect(
      screen.getByRole("region", { name: "Agentenkarte tactic" }),
    ).toBeDefined();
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
      // The execution graph (F-18.03) is a separate read and no reload of the events.
      if (url.pathname.endsWith("/agent-graph"))
        return new Response(JSON.stringify({ run_id: RUN, sequence: 0 }));
      loads += 1;
      const after = Number(url.searchParams.get("after"));
      return new Response(
        JSON.stringify(stored.filter((e) => e.sequence > after)),
      );
    };
    render(<AgentExplorer runId={RUN} fetchFn={fetchFn} retryMs={60_000} />);
    expect(await screen.findByText("Läuft")).toBeDefined();
    expect(
      within(screen.getByRole("list", { name: "Agenten" })).getByText("tactic"),
    ).toBeDefined();
    expect(loads).toBe(1);
  });
});
