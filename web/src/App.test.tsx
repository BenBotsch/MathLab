import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "./App";
import type { EventEnvelope } from "./api";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

const run = (id: string, status: string, last: number) => ({
  run_id: id,
  title: id,
  status,
  last_sequence: last,
  pause_reason: null,
});

const metrics = {
  agents_active: 1,
  agents_completed: 0,
  proof_attempts: 0,
  search_branches: 0,
  verified_lemmas: 0,
  verified_proofs: 0,
  open_obligations: 1,
  tokens_used: 0,
  attempts_without_token_count: 0,
};

function respond(body: unknown, status = 200): typeof fetch {
  return async () => new Response(JSON.stringify(body), { status });
}

afterEach(cleanup);

beforeAll(() => {
  // React Flow measures its container; jsdom has no layout engine.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

const goal = (sequence: number, id: string, text: string): EventEnvelope => ({
  event_id: `e${sequence}`,
  sequence,
  timestamp: "2026-11-29T12:00:00Z",
  type: "proof.goal.created",
  schema_version: 1,
  run_id: "a1",
  trace_id: "t",
  payload: { proof_node_id: id, goal: text },
});

/** Backend of one run with the given events; the stream stays unavailable. */
const backendWith =
  (events: readonly EventEnvelope[]): typeof fetch =>
  async (input) => {
    const url = String(input);
    const body = url.endsWith("/runs")
      ? { runs: [run("a1", "RUNNING", events.length)] }
      : url.includes("/events")
        ? url.includes("after=0")
          ? events
          : []
        : url.endsWith("/proof-graph")
          ? { run_id: "a1", sequence: 2, graph: { nodes: {}, steps: {} } }
          : url.includes("/stream")
            ? null
            : {
                ...run("a1", "RUNNING", 2),
                state_version: 0,
                metrics: { model_calls_used: 0, runtime_seconds_used: 0 },
                run_metrics: metrics,
                created: null,
                remaining: null,
              };
    return body === null
      ? new Response(null, { status: 503 })
      : new Response(JSON.stringify(body));
  };

/** Backend of one run with a proof graph of two root goals. */
const backend = backendWith([
  goal(1, "P", "Haupttheorem"),
  goal(2, "Q", "Nebensatz"),
]);

beforeAll(() => loadViews("#/active-runs?run=a1&tab=graph"), LOAD_HOOK_MS);

describe("App", () => {
  it("shows the runs from GET /runs", async () => {
    const fetchFn = respond({
      runs: [run("a1", "RUNNING", 7), run("b2", "COMPLETED", 12)],
    });
    render(<App fetchFn={fetchFn} />);
    expect(await screen.findByRole("button", { name: "a1" })).toBeTruthy();
    expect(screen.getByText("Abgeschlossen")).toBeTruthy();
    expect(screen.getByText("12")).toBeTruthy();
  });

  it("opens the run header when a run is selected", async () => {
    const fetchFn: typeof fetch = async (input) =>
      new Response(
        JSON.stringify(
          String(input).endsWith("/runs")
            ? { runs: [run("a1", "RUNNING", 7)] }
            : {
                ...run("a1", "RUNNING", 7),
                state_version: 0,
                metrics: { model_calls_used: 0, runtime_seconds_used: 0 },
                run_metrics: metrics,
                created: null,
                remaining: null,
              },
        ),
      );
    render(<App fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    expect(
      await screen.findByRole("banner", { name: "Run-Header" }),
    ).toBeTruthy();
    expect(
      await screen.findByRole("region", { name: "Statuskarten" }),
    ).toBeTruthy();
  });

  it("says when there are no runs", async () => {
    render(<App fetchFn={respond({ runs: [] })} />);
    expect(await screen.findByText("Keine Runs vorhanden.")).toBeTruthy();
  });

  it("shows the API error instead of an empty list", async () => {
    render(
      <App fetchFn={respond({ error: "UNAVAILABLE", message: "down" }, 503)} />,
    );
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Dienst nicht verfügbar: down",
    );
  });

  it("reports an unreachable backend", async () => {
    const fetchFn: typeof fetch = async () => {
      throw new TypeError("fetch failed");
    };
    render(<App fetchFn={fetchFn} />);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Backend nicht erreichbar",
    );
  });

  it("keeps run list and compared runs in the store across a view change (F-15.15)", async () => {
    render(<App fetchFn={respond({ runs: [run("a1", "RUNNING", 3)] })} />);
    const box = await screen.findByRole("checkbox", {
      name: "Run a1 vergleichen",
    });
    fireEvent.click(box);
    fireEvent.click(
      screen.getByRole("button", { name: "Workflows (geplant)" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Active Runs" }));
    // The list comes from the store at once, before the reload answers.
    expect(screen.queryByText("Lade Runs …")).toBeNull();
    expect(
      (
        screen.getByRole("checkbox", {
          name: "Run a1 vergleichen",
        }) as HTMLInputElement
      ).checked,
    ).toBe(true);
  });

  it("keeps the selected run and node when the view changes", async () => {
    render(<App fetchFn={backend} />);
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    fireEvent.click(screen.getByRole("tab", { name: "Beweisgraph" }));
    const node = (await screen.findByText("Nebensatz")).closest(
      ".react-flow__node",
    )!;
    fireEvent.click(node);
    const inspector = screen.getByRole("region", { name: "Detail Inspector" });
    await waitFor(() => expect(inspector.textContent).toContain("Knoten Q"));

    fireEvent.click(
      screen.getByRole("button", { name: "Workflows (geplant)" }),
    );
    expect(screen.queryByText("Nebensatz")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Active Runs" }));

    const again = (await screen.findByText("Nebensatz")).closest(
      ".react-flow__node",
    )!;
    expect(again.classList.contains("selected")).toBe(true);
    await waitFor(() =>
      expect(
        screen.getByRole("region", { name: "Detail Inspector" }).textContent,
      ).toContain("Knoten Q"),
    );
    expect(
      screen.getByRole("button", { name: "a1" }).getAttribute("aria-pressed"),
    ).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "Auswahl aufheben" }));
    expect(again.classList.contains("selected")).toBe(false);
  });

  it("selects the node of a clicked event in graph and inspector (UI §8.3)", async () => {
    const event = (
      sequence: number,
      type: string,
      payload: Record<string, unknown>,
    ): EventEnvelope => ({ ...goal(sequence, "", ""), type, payload });
    const { container } = render(
      <App
        fetchFn={backendWith([
          goal(1, "P", "Haupttheorem"),
          goal(2, "Q", "Nebensatz"),
          event(3, "proof.expansion.created", {
            expansion_id: "X",
            goal_node_id: "Q",
            action_kind: "TACTIC",
            action: "simp",
            step_id: "s1",
          }),
          event(4, "proof.step.rejected", {
            step_id: "s1",
            failure_code: "LEAN_ERROR",
          }),
        ])}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    fireEvent.click(screen.getByRole("tab", { name: "Beweisgraph" }));
    const row = await screen.findByRole("button", {
      name: "proof.step.rejected: Knoten X auswählen",
    });
    fireEvent.click(row);

    await waitFor(() =>
      expect(
        container
          .querySelector('.react-flow__node[data-id="X"]')
          ?.classList.contains("selected"),
      ).toBe(true),
    );
    const inspector = screen.getByRole("region", { name: "Detail Inspector" });
    await waitFor(() => expect(inspector.textContent).toContain("LEAN_ERROR"));
    expect(row.hasAttribute("data-selected")).toBe(true);
  });

  it("keeps selection and filters when the detail level changes (F-15.08)", async () => {
    render(<App fetchFn={backend} />);
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    fireEvent.click(screen.getByRole("tab", { name: "Beweisgraph" }));
    const node = (await screen.findByText("Nebensatz")).closest(
      ".react-flow__node",
    )!;
    fireEvent.click(node);
    const search = (
      await screen.findByRole("form", {
        name: "Timeline filtern",
      })
    ).querySelector('input[type="search"]') as HTMLInputElement;
    fireEvent.change(search, { target: { value: "Neben" } });
    const card = () =>
      screen.getByText("Nebensatz").closest(".proof-node-card")!;
    const level = (name: string) =>
      fireEvent.click(
        within(screen.getByRole("group", { name: "Detailtiefe" })).getByRole(
          "button",
          { name: `Detailtiefe ${name}` },
        ),
      );

    level("Overview");
    expect(card().getAttribute("data-compact")).toBe("true");
    level("Inspect");
    expect(card().hasAttribute("data-compact")).toBe(false);
    level("Explore");

    for (const step of ["Overview", "Inspect", "Explore"]) {
      level(step);
      expect(
        screen
          .getByText("Nebensatz")
          .closest(".react-flow__node")!
          .classList.contains("selected"),
      ).toBe(true);
      expect(search.isConnected && search.value).toBe("Neben");
      expect(
        within(screen.getByRole("group", { name: "Detailtiefe" }))
          .getByRole("button", { name: `Detailtiefe ${step}` })
          .getAttribute("aria-pressed"),
      ).toBe("true");
    }
  });

  it("offers search and filters for graph and timeline once a run is open (UI §14.4)", async () => {
    render(<App fetchFn={backend} />);
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    fireEvent.click(screen.getByRole("tab", { name: "Beweisgraph" }));
    const timelineFilter = await screen.findByRole("form", {
      name: "Timeline filtern",
    });
    expect(timelineFilter.querySelector('input[type="search"]')).not.toBeNull();
    expect(
      (await screen.findByRole("group", { name: "Filter" })).closest(
        ".proof-graph",
      ),
    ).not.toBeNull();
  });
});
