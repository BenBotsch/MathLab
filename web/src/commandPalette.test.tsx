import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "./App";
import { breadcrumbs, filterCommands, paletteCommands } from "./commands";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

afterEach(cleanup);

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status });

const backend: typeof fetch = async (input) => {
  const url = String(input);
  if (url.endsWith("/runs"))
    return json({
      runs: [
        {
          run_id: "a1",
          title: "a1",
          status: "RUNNING",
          last_sequence: 2,
          pause_reason: null,
        },
      ],
    });
  if (url.endsWith("/proof-graph"))
    return json({
      run_id: "a1",
      sequence: 2,
      graph: {
        attempts: {},
        nodes: {
          n1: { goal: "Root goal", parent_node_id: null, status: "WAITING" },
          n2: { goal: "Sum is even", parent_node_id: "n1", status: "WAITING" },
        },
      },
    });
  return json({ error: "not_found", message: "no" }, 404);
};

const ctrlK = () => fireEvent.keyDown(document, { key: "k", ctrlKey: true });

beforeAll(
  () => loadViews("#/active-runs?run=a1&tab=graph", "#/settings", "#/methods"),
  LOAD_HOOK_MS,
);

describe("breadcrumbs and command palette (F-15.21)", () => {
  it("builds crumbs for page, run and node", () => {
    expect(breadcrumbs("settings", null, null)).toEqual([
      { kind: "page", label: "Settings" },
    ]);
    expect(
      breadcrumbs("active-runs", "abcdef012345", "n2").map((c) => c.kind),
    ).toEqual(["page", "run", "node"]);
    // A node without a run is not shown: node ids belong to one run.
    expect(breadcrumbs("active-runs", null, "n2")).toHaveLength(1);
  });

  it("filters commands by every word of the query", () => {
    const all = paletteCommands({ n1: { goal: "Sum is even" } });
    expect(filterCommands(all, "even sum").map((c) => c.id)).toEqual([
      "node:n1",
    ]);
    expect(filterCommands(all, "zzz")).toEqual([]);
  });

  it("follows the selection in the view state", async () => {
    render(<App fetchFn={backend} />);
    const crumbs = screen.getByRole("navigation", { name: "Brotkrumen" });
    expect(crumbs.textContent).toBe("Active Runs");
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    await waitFor(() => expect(crumbs.textContent).toContain("Run a1"));
    ctrlK();
    fireEvent.mouseDown(
      await screen.findByRole("option", { name: /Sum is even/ }),
    );
    await waitFor(() => expect(crumbs.textContent).toContain("Knoten n2"));
    expect(window.location.hash).toContain("tab=graph");
  });

  it("opens with Ctrl+K, navigates with Enter and closes with Escape", async () => {
    render(<App fetchFn={backend} />);
    expect(screen.queryByRole("dialog", { name: "Befehlspalette" })).toBeNull();
    ctrlK();
    const input = await screen.findByRole("searchbox", {
      name: "Befehl oder Knoten suchen",
    });
    fireEvent.keyDown(input, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Befehlspalette" })).toBeNull();

    ctrlK();
    const again = await screen.findByRole("searchbox", {
      name: "Befehl oder Knoten suchen",
    });
    fireEvent.change(again, { target: { value: "settings" } });
    fireEvent.keyDown(again, { key: "Enter" });
    expect(screen.queryByRole("dialog", { name: "Befehlspalette" })).toBeNull();
    expect(screen.getByRole("button", { current: "page" }).textContent).toBe(
      "Settings",
    );
    expect(
      screen.getByRole("navigation", { name: "Brotkrumen" }).textContent,
    ).toBe("Settings");
  });
});
