import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { Timeline, TimelineView } from "./components/Timeline";
import {
  chronological,
  describeEvent,
  EVENT_DISPLAY,
  eventNodes,
} from "./timeline";

const RUN = "run-1";

function envelope(
  sequence: number,
  type: string,
  payload: Record<string, unknown> = {},
  extra: Partial<EventEnvelope> = {},
): EventEnvelope {
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: `2026-11-29T12:00:${String(sequence).padStart(2, "0")}Z`,
    type,
    schema_version: 1,
    run_id: RUN,
    trace_id: "t",
    payload,
    ...extra,
  };
}

/** The fifteen event types of UI §8.1 with a typical payload and the expected display. */
const CASES: readonly [string, Record<string, unknown>, string, string][] = [
  [
    "agent.started",
    { agent_id: "tactic-1", task_id: "T1" },
    "Info",
    "Agent tactic-1 gestartet (T1)",
  ],
  [
    "hypothesis.created",
    { statement: "n ist gerade" },
    "Info",
    "Neue Hypothese: n ist gerade",
  ],
  [
    "strategy.selected",
    { method: "induction" },
    "Info",
    "Methode gewählt: induction",
  ],
  [
    "proof.branch.created",
    { branch_id: "b" },
    "Info",
    "Suchgraph verzweigt sich",
  ],
  [
    "proof.goal.created",
    { goal: "a + b = b + a" },
    "Info",
    "Neues Ziel: a + b = b + a",
  ],
  ["proof.step.proposed", { tactic: "simp" }, "Info", "Taktikkandidat: simp"],
  [
    "proof.step.verified",
    { step_id: "s" },
    "Erfolg",
    "Schritt formal bestätigt",
  ],
  [
    "proof.step.rejected",
    { failure_code: "TACTIC_FAILED", message: "no goals" },
    "Fehler",
    "Schritt abgelehnt (TACTIC_FAILED): no goals",
  ],
  ["lemma.verified", { lemma_id: "l" }, "Erfolg", "Lemma formal verifiziert"],
  [
    "symbolic.calculation.completed",
    { operation: "expand", expression: "(a+b)^2", result: "a^2+2ab+b^2" },
    "Info",
    "Symbolische Rechnung expand: (a+b)^2 → a^2+2ab+b^2",
  ],
  [
    "simulation.run.completed",
    { experiment: "scan", seed: 7 },
    "Info",
    "Simulation scan abgeschlossen (Seed 7)",
  ],
  [
    "simulation.sample.received",
    { sample_index: 3 },
    "Info",
    "Simulationsprobe 3 empfangen",
  ],
  [
    "counterexample.found",
    { description: "n = 3" },
    "Warnung",
    "Widerlegungswarnung: Gegenbeispiel gefunden (n = 3)",
  ],
  [
    "budget.updated",
    { model_calls_used: 4, runtime_seconds_used: 12.5 },
    "Info",
    "Budget: 4 Modellaufrufe, 12.5 s",
  ],
  ["run.paused", { reason: "Benutzer" }, "Warnung", "Run pausiert (Benutzer)"],
  [
    "run.completed",
    { final_status: "COMPLETED" },
    "Erfolg",
    "Run beendet: Abgeschlossen",
  ],
];

afterEach(cleanup);

describe("timeline display", () => {
  it("covers the fifteen event types of UI §8.1 and the tool events", () => {
    expect(Object.keys(EVENT_DISPLAY).sort()).toEqual(
      [
        ...CASES.map(([type]) => type),
        "agent.tool.called",
        "agent.tool.finished",
        "proof.verification.revoked",
      ].sort(),
    );
  });

  it.each(CASES)(
    "%s has a defined display",
    (type, payload, severity, text) => {
      render(<TimelineView events={[envelope(1, type, payload)]} />);
      const row = within(screen.getByRole("listitem"));
      expect(row.getByText(type)).toBeDefined();
      expect(row.getByText(severity)).toBeDefined();
      expect(row.getByText(text)).toBeDefined();
    },
  );

  it("marks a failed run as error and unknown types by their name", () => {
    expect(
      describeEvent(envelope(1, "run.completed", { final_status: "FAILED" }))
        .severity,
    ).toBe("error");
    expect(describeEvent(envelope(1, "knowledge.updated"))).toEqual({
      severity: "info",
      text: "knowledge.updated",
    });
  });

  it("shows the agent and orders events by time", () => {
    const late = envelope(2, "run.paused");
    const early = {
      ...envelope(1, "agent.started", { agent_id: "a" }),
      timestamp: "2026-11-29T11:00:00Z",
      sequence: 3,
    };
    expect(chronological([late, early]).map((e) => e.event_id)).toEqual([
      early.event_id,
      late.event_id,
    ]);
    render(
      <TimelineView
        events={[
          envelope(
            1,
            "strategy.selected",
            { method: "m" },
            { agent_id: "planner" },
          ),
        ]}
      />,
    );
    expect(
      screen.getByText("planner", { selector: ".timeline-agent" }),
    ).toBeDefined();
  });

  it("renders only a window of a long list", () => {
    const many = Array.from({ length: 5000 }, (_, i) =>
      envelope(i + 1, "budget.updated", {
        model_calls_used: i,
        runtime_seconds_used: 0,
      }),
    );
    render(<TimelineView events={many} />);
    const rows = screen.getAllByRole("listitem");
    expect(rows.length).toBeGreaterThan(0);
    expect(rows.length).toBeLessThan(50);
  });
});

describe("live timeline", () => {
  function stream(...messages: EventEnvelope[]): Response {
    return new Response(
      messages
        .map(
          (e) =>
            `id: ${e.sequence}\nevent: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`,
        )
        .join(""),
    );
  }

  it("shows an agent event that arrives during the run", async () => {
    const stored = [envelope(1, "run.created", { title: "Odd Sum" })];
    const live = envelope(
      2,
      "agent.started",
      { agent_id: "tactic-1" },
      { agent_id: "tactic-1" },
    );
    let streamed = false;
    const fetchFn: typeof fetch = async (input) => {
      const url = new URL(String(input), "http://x");
      if (url.pathname.endsWith("/stream")) {
        if (streamed) return new Promise<Response>(() => {});
        streamed = true;
        return stream(live);
      }
      const after = Number(url.searchParams.get("after"));
      return new Response(
        JSON.stringify(stored.filter((e) => e.sequence > after)),
      );
    };
    render(<Timeline runId={RUN} fetchFn={fetchFn} retryMs={60_000} />);
    expect(await screen.findByText("Agent tactic-1 gestartet")).toBeDefined();
    expect(screen.getAllByText("run.created").length).toBeGreaterThan(0);
  });

  it("reports a failed load", async () => {
    const fetchFn: typeof fetch = async () =>
      new Response("down", { status: 503 });
    render(<Timeline runId={RUN} fetchFn={fetchFn} retryMs={60_000} />);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Timeline nicht ladbar",
    );
  });
});

describe("eventNodes", () => {
  it("maps events to their node, steps through their proposal", () => {
    const nodes = eventNodes([
      envelope(1, "proof.goal.created", { proof_node_id: "g" }),
      envelope(2, "proof.expansion.created", {
        expansion_id: "x",
        goal_node_id: "g",
      }),
      envelope(
        3,
        "proof.step.proposed",
        { step_id: "s" },
        { proof_node_id: "g" },
      ),
      envelope(4, "proof.step.rejected", { step_id: "s" }),
      envelope(5, "proof.step.rejected", { step_id: "unknown" }),
      envelope(6, "run.started"),
    ]);
    expect([...nodes]).toEqual([
      ["e1", "g"],
      ["e2", "x"],
      ["e3", "g"],
      ["e4", "g"],
    ]);
  });

  it("keeps rows without a selection handler passive", () => {
    render(
      <TimelineView
        events={[envelope(1, "proof.goal.created", { proof_node_id: "g" })]}
      />,
    );
    expect(screen.queryByRole("button", { name: /Knoten g/ })).toBeNull();
  });
});
