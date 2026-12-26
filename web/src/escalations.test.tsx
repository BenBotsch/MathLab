import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventEnvelope } from "./api";
import { EscalationTasksView } from "./components/EscalationTasks";
import { openEscalations } from "./escalations";

afterEach(cleanup);

let sequence = 0;
function envelope(
  type: string,
  payload: Record<string, unknown>,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-12-06T12:00:00Z",
    type,
    schema_version: 1,
    run_id: "run-1",
    trace_id: "t",
    payload,
  };
}

const requested = (id: string, node: string) =>
  envelope("human.escalation.requested", {
    escalation_id: id,
    proof_node_id: node,
    agent_id: "a1",
    execution_id: "x",
    reason_code: "AMBIGUOUS_FORMALIZATION",
    reason: "n could be natural or integer",
  });
const resolved = (id: string) =>
  envelope("human.escalation.resolved", {
    escalation_id: id,
    proof_node_id: "n1",
    resolution: "natural",
  });

function server(reject = false) {
  const sent: Record<string, unknown>[] = [];
  const fetchFn = (async (_url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      sent.push(JSON.parse(String(init.body)) as Record<string, unknown>);
      return reject
        ? new Response(
            JSON.stringify({
              type: "CONFLICT",
              detail: "escalation is not open",
            }),
            { status: 409 },
          )
        : new Response(JSON.stringify({ state_version: 4 }), { status: 200 });
    }
    return new Response(JSON.stringify({ state_version: 3 }), { status: 200 });
  }) as typeof fetch;
  return { sent, fetchFn };
}

describe("escalation tasks (F-20.16)", () => {
  it("derives open escalations until their resolution event", () => {
    sequence = 0;
    const evs = [requested("e1", "n1"), requested("e2", "n2"), resolved("e1")];
    expect(openEscalations(evs).map((e) => e.escalationId)).toEqual(["e2"]);
  });

  it("shows a task with reason and node and removes it only after the resolution event", async () => {
    sequence = 0;
    const { sent, fetchFn } = server();
    const onSelect = vi.fn();
    const evs = [requested("e1", "n1")];
    const { rerender } = render(
      <EscalationTasksView
        runId="run-1"
        events={evs}
        fetchFn={fetchFn}
        onSelectNode={onSelect}
      />,
    );
    const tasks = screen.getByRole("region", { name: "Offene Eskalationen" });
    expect(tasks.textContent).toContain("Mehrdeutige Formalisierung");
    expect(tasks.textContent).toContain("wartet auf Antwort");
    fireEvent.click(within(tasks).getByRole("button", { name: /Knoten n1/ }));
    expect(onSelect).toHaveBeenCalledWith("n1");
    fireEvent.change(within(tasks).getByLabelText("Antwort"), {
      target: { value: "natural" },
    });
    fireEvent.click(within(tasks).getByRole("button", { name: "Antworten" }));
    await waitFor(() => expect(within(tasks).getByRole("status")).toBeTruthy());
    expect(sent).toEqual([
      expect.objectContaining({
        type: "escalation.resolve",
        expected_state_version: 3,
        parameters: { escalation_id: "e1", resolution: "natural" },
      }),
    ]);
    // The acknowledgement alone keeps the task.
    expect(
      screen.queryByRole("region", { name: "Offene Eskalationen" }),
    ).not.toBeNull();
    rerender(
      <EscalationTasksView
        runId="run-1"
        events={[...evs, resolved("e1")]}
        fetchFn={fetchFn}
      />,
    );
    expect(
      screen.queryByRole("region", { name: "Offene Eskalationen" }),
    ).toBeNull();
  });

  it("offers no proof node for a question of a problem intake (F-22.10)", () => {
    sequence = 0;
    const form = envelope("problem.canonicalized", {
      problem_id: "p1",
      canonical_form_id: "c1",
    });
    render(
      <EscalationTasksView
        runId="run-1"
        events={[form, requested("e1", "c1")]}
      />,
    );
    const tasks = screen.getByRole("region", { name: "Offene Eskalationen" });
    expect(tasks.textContent).toContain("Run wartet auf Antwort");
    expect(within(tasks).queryByRole("button", { name: /Knoten/ })).toBeNull();
    expect(within(tasks).getByLabelText("Antwort")).toBeTruthy();
  });

  it("shows a backend rejection", async () => {
    sequence = 0;
    const { fetchFn } = server(true);
    render(
      <EscalationTasksView
        runId="run-1"
        events={[requested("e1", "n1")]}
        fetchFn={fetchFn}
      />,
    );
    fireEvent.change(screen.getByLabelText("Antwort"), {
      target: { value: "natural" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Antworten" }));
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toContain("409"),
    );
  });
});
