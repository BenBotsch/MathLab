import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { ProofGraphView } from "./components/ProofGraph";
import {
  buildProofGraph,
  collapseBelow,
  DEFAULT_DEPTH,
  defaultCollapsed,
  LARGE_GRAPH,
  toFlow,
} from "./proofGraph";

/**
 * Large proof graphs (UI §18.1, §21 Epic UI-03; F-16.09).
 *
 * Assumption of the backlog, documented here: a run produces at most about 5000 graph nodes, so
 * the test graph has exactly 5000 (2500 goals, 2500 expansions, each goal split into two
 * subgoals). "Bedienbar" is checked as: the view model is built in well under a second, the first
 * view shows only the summarised top of the tree, and zoom, pan and expanding a summary work
 * without rendering the whole graph. jsdom has no layout engine, so frame times in a real browser
 * are not measured here.
 */
const SIZE = 5000;
/** Time budget for building the view model of 5000 nodes; generous for slow CI machines. */
const BUDGET_MS = 1500;

function largeRun(size: number): EventEnvelope[] {
  const events: EventEnvelope[] = [];
  const add = (type: string, payload: Record<string, unknown>) =>
    events.push({
      event_id: `e${events.length + 1}`,
      sequence: events.length + 1,
      timestamp: "2026-11-30T12:00:00Z",
      type,
      schema_version: 1,
      run_id: "run-large",
      trace_id: "t",
      payload,
    });
  add("proof.goal.created", { proof_node_id: "g0", goal: "Ziel g0" });
  let nodes = 1;
  const queue = ["g0"];
  while (nodes < size && queue.length > 0) {
    const goal = queue.shift()!;
    const expansion = `x${goal}`;
    add("proof.expansion.created", {
      expansion_id: expansion,
      goal_node_id: goal,
      action: `Zerlegung ${goal}`,
      action_kind: "induction",
    });
    nodes += 1;
    for (const side of ["a", "b"]) {
      if (nodes >= size) break;
      const id = `${goal}${side}`;
      add("proof.goal.created", {
        proof_node_id: id,
        goal: `Ziel ${id}`,
        parent_node_id: expansion,
      });
      nodes += 1;
      queue.push(id);
    }
  }
  return events;
}

beforeAll(() => {
  // React Flow measures its container; jsdom has no layout engine.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  // A 1200 x 800 pixel canvas, so React Flow can tell which nodes lie in the viewport.
  for (const [key, value] of [
    ["offsetWidth", 1200],
    ["offsetHeight", 800],
  ] as const)
    Object.defineProperty(HTMLElement.prototype, key, {
      configurable: true,
      get: () => value,
    });
});

afterAll(() => {
  for (const key of ["offsetWidth", "offsetHeight"])
    delete (HTMLElement.prototype as unknown as Record<string, unknown>)[key];
});

afterEach(cleanup);

describe("large proof graph", () => {
  const events = largeRun(SIZE);

  it("builds the view model of all 5000 nodes within the budget", () => {
    const start = performance.now();
    const model = buildProofGraph(events);
    const flow = toFlow(model);
    const elapsed = performance.now() - start;
    expect(model.nodes).toHaveLength(SIZE);
    expect(flow.nodes).toHaveLength(SIZE);
    expect(elapsed).toBeLessThan(BUDGET_MS);
  });

  it("summarises the subtrees below the default depth", () => {
    const model = buildProofGraph(events);
    const collapsed = defaultCollapsed(model);
    expect(SIZE).toBeGreaterThanOrEqual(LARGE_GRAPH);
    expect(collapsed.size).toBeGreaterThan(0);
    const flow = toFlow(model, new Map(), { collapsed });
    expect(flow.nodes.length).toBeLessThan(20);
    const hidden = flow.nodes.reduce(
      (sum, n) => sum + (n.data.hidden?.count ?? 0),
      0,
    );
    expect(flow.nodes.length + hidden).toBe(SIZE);
    expect(
      Math.max(...flow.nodes.map((n) => n.position.y)) / 190,
    ).toBeLessThanOrEqual(DEFAULT_DEPTH);
  });

  it("expands a summary only down to the default depth", () => {
    const model = buildProofGraph(events);
    const below = collapseBelow(model, "xg0a");
    // xg0a -> 2 goals -> 2 expansions -> 4 goals: the goals three levels down.
    expect([...below].sort()).toEqual(["g0aaa", "g0aab", "g0aba", "g0abb"]);
  });

  it("leaves a small graph expanded", () => {
    expect(
      defaultCollapsed(buildProofGraph(largeRun(LARGE_GRAPH - 1))),
    ).toEqual(new Set());
  });

  it("stays usable when expanding a summary, zooming and panning", () => {
    const { container } = render(<ProofGraphView events={events} />);
    const rendered = () =>
      container.querySelectorAll(".react-flow__node").length;
    expect(rendered()).toBeLessThan(20);

    // Expand the largest summary.
    const expand = [...container.querySelectorAll("button")].find(
      (b) => b.textContent === "Ausklappen",
    )!;
    const hiddenBefore = /(\d+) verborgen/.exec(
      expand.closest(".react-flow__node")!.textContent!,
    )![1];
    const start = performance.now();
    fireEvent.click(expand);
    expect(performance.now() - start).toBeLessThan(BUDGET_MS);
    // The summary is gone, the next ones down are summarised instead, and only nodes inside the
    // viewport reach the DOM.
    expect(container.textContent).not.toContain(`${hiddenBefore} verborgen`);
    expect(container.textContent).toContain("verborgen");
    expect(rendered()).toBeLessThan(40);

    // Zoom with the controls.
    const viewport = () =>
      container.querySelector(".react-flow__viewport")!.getAttribute("style");
    const initial = viewport();
    fireEvent.click(screen.getByRole("button", { name: "Zoom In" }));
    expect(viewport()).not.toBe(initial);
    fireEvent.click(screen.getByRole("button", { name: "Zoom Out" }));

    // Pan: drag the empty canvas; the viewport moves with the pointer.
    const pane = container.querySelector(".react-flow__pane")!;
    const view = pane.ownerDocument.defaultView!;
    const mouse = (target: EventTarget, type: string, x: number, y: number) => {
      const event = new view.MouseEvent(type, {
        bubbles: true,
        clientX: x,
        clientY: y,
        button: 0,
      });
      // d3-drag reads event.view.document; jsdom rejects the test window in the constructor.
      Object.defineProperty(event, "view", { value: view });
      target.dispatchEvent(event);
    };
    const beforePan = viewport();
    mouse(pane, "mousedown", 10, 10);
    mouse(view, "mousemove", 200, 120);
    mouse(view, "mouseup", 200, 120);
    expect(viewport()).not.toBe(beforePan);
    expect(rendered()).toBeLessThan(40);
  });
});
