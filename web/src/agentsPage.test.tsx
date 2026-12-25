import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { queuedTasks, waitSeconds } from "./agents";
import { AgentsPage } from "./components/AgentsPage";

afterEach(cleanup);

let sequence = 0;
function envelope(
  run: string,
  type: string,
  payload: Record<string, unknown>,
  second: number,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: `2026-12-01T12:00:${String(second).padStart(2, "0")}Z`,
    type,
    schema_version: 1,
    run_id: run,
    trace_id: "t",
    payload,
    agent_id: null,
    proof_node_id: null,
  };
}

const followUp = (run: string, task: string, second: number) =>
  envelope(
    run,
    "agent.follow_up.requested",
    { task_id: task, agent_id: "prover", origin_task_id: "t0" },
    second,
  );
const started = (run: string, task: string, second: number) =>
  envelope(
    run,
    "agent.started",
    {
      execution_id: `x-${task}`,
      agent_id: "prover",
      agent_version: "1",
      task_id: task,
      model: "m-1",
    },
    second,
  );

describe("queuedTasks", () => {
  it("keeps requested tasks until an agent starts them", () => {
    const events = [
      followUp("r", "a", 1),
      followUp("r", "b", 2),
      started("r", "a", 3),
      envelope("r", "lemma.recheck.requested", { task_id: "c" }, 4),
    ];
    const queue = queuedTasks(events);
    expect(queue.map((t) => t.taskId)).toEqual(["b"]);
    expect(queue[0]?.request).toBe("Folgeauftrag");
  });

  it("measures the wait time from the request", () => {
    const [task] = queuedTasks([followUp("r", "b", 10)]);
    if (!task) throw new Error("no task");
    expect(waitSeconds(task, Date.parse("2026-12-01T12:01:10Z"))).toBe(60);
    expect(waitSeconds({ ...task, requestedAt: "x" }, 0)).toBeNull();
  });
});

describe("AgentsPage", () => {
  it("shows agents of all runs and waiting tasks with their wait time", async () => {
    const events: Record<string, EventEnvelope[]> = {
      r1: [started("r1", "a", 1), followUp("r1", "q", 5)],
      r2: [started("r2", "b", 2)],
    };
    // Each run numbers its events from 1 without gaps.
    for (const list of Object.values(events))
      list.forEach((e, i) => Object.assign(e, { sequence: i + 1 }));
    const fetchFn = ((input: RequestInfo | URL) => {
      const url = String(input);
      const run = /\/runs\/(r\d)\/events\?after=(\d+)/.exec(url);
      const body = url.endsWith("/runs")
        ? {
            runs: ["r1", "r2", "r3"].map((id) => ({
              run_id: id,
              status: "RUNNING",
              last_sequence: 1,
            })),
          }
        : run && run[1] !== "r3"
          ? run[2] === "0"
            ? (events[run[1] ?? ""] ?? [])
            : []
          : null;
      return Promise.resolve(
        body === null
          ? new Response("{}", { status: 503 })
          : new Response(JSON.stringify(body), { status: 200 }),
      );
    }) as typeof fetch;
    render(
      <AgentsPage
        fetchFn={fetchFn}
        now={() => Date.parse("2026-12-01T12:00:35Z")}
      />,
    );
    const queue = await screen.findByRole("region", { name: "Warteschlangen" });
    const row = within(queue).getByText("q").closest("tr");
    if (!row) throw new Error("no queue row");
    expect(row.textContent).toContain("30 s");
    expect(row.textContent).toContain("Folgeauftrag");
    expect(
      screen.getByRole("region", { name: "Agenten von r2" }).textContent,
    ).toContain("m-1");
    expect(screen.getByRole("alert").textContent).toContain("r3");
  });
});
