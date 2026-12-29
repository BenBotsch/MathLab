import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "./App";
import { NAVIGATION } from "./navigation";
import { PAGES } from "./pages";
import { formatRoute, parseRoute } from "./route";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

/** Backend with one run; every other read fails, which the views report on their own. */
const backend: typeof fetch = async (input) =>
  String(input).endsWith("/runs")
    ? new Response(
        JSON.stringify({
          runs: [
            {
              run_id: "a1",
              title: "a1",
              status: "RUNNING",
              last_sequence: 1,
              pause_reason: null,
            },
          ],
        }),
      )
    : new Response(JSON.stringify({ error: "x", message: "y" }), {
        status: 404,
      });

const renderApp = () =>
  render(
    <StrictMode>
      <App fetchFn={backend} />
    </StrictMode>,
  );
const open = (name: string) =>
  fireEvent.click(
    within(
      screen.getByRole("navigation", { name: "Hauptnavigation" }),
    ).getByRole("button", { name }),
  );
const currentPage = () =>
  within(screen.getByRole("navigation", { name: "Hauptnavigation" }))
    .getAllByRole("button")
    .find((button) => button.getAttribute("aria-current") === "page")
    ?.textContent;
const crumbs = () =>
  screen.getByRole("navigation", { name: "Brotkrumen" }).textContent;

/** Move through the history and wait for the browser to report it. */
const travel = (step: () => void) =>
  act(
    () =>
      new Promise<void>((resolve) => {
        window.addEventListener("popstate", () => resolve(), { once: true });
        step();
      }),
  );

afterEach(cleanup);
beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

beforeAll(
  () => loadViews("#/active-runs?run=a1", "#/settings", "#/methods"),
  LOAD_HOOK_MS,
);

describe("route", () => {
  it("round-trips page, run and node, including reserved characters", () => {
    const route = {
      page: "experiments",
      runId: "r 1&x",
      nodeId: "n#2?",
      tab: "overview" as const,
      lab: "symbolic" as const,
    };
    expect(parseRoute(formatRoute(route))).toEqual(route);
  });

  it("leaves out what is not selected", () => {
    expect(
      formatRoute({
        page: "overview",
        runId: null,
        nodeId: null,
        tab: "overview",
        lab: "attempts",
      }),
    ).toBe("#/overview");
  });

  it("opens the start page for an empty or unknown address", () => {
    for (const hash of ["", "#", "#/nowhere", "#/?run="])
      expect(parseRoute(hash)).toEqual({
        page: "active-runs",
        runId: null,
        nodeId: null,
        tab: "overview",
        lab: "attempts",
      });
  });

  it("has a table entry for exactly the implemented pages", () => {
    const implemented = NAVIGATION.flatMap((group) => group.entries)
      .filter((entry) => entry.implemented)
      .map((entry) => entry.id);
    expect(Object.keys(PAGES).sort()).toEqual(implemented.sort());
  });
});

describe("App addresses (F-15.26)", () => {
  it("restores page, run and node from the URL", async () => {
    window.history.replaceState(null, "", "#/active-runs?run=a1&node=n1");
    renderApp();
    expect(currentPage()).toBe("Active Runs");
    expect(crumbs()).toContain("a1");
    expect(crumbs()).toContain("n1");
    expect(window.location.hash).toBe("#/active-runs?run=a1&node=n1");
    expect(
      (await screen.findByRole("button", { name: "a1" })).getAttribute(
        "aria-pressed",
      ),
    ).toBe("true");
  });

  it("writes page and run into the URL and survives a reload", async () => {
    renderApp();
    expect(window.location.hash).toBe("#/active-runs");
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    expect(window.location.hash).toBe("#/active-runs?run=a1");
    open("Settings");
    expect(window.location.hash).toBe("#/settings?run=a1");
    cleanup();
    renderApp();
    expect(currentPage()).toBe("Settings");
    expect(crumbs()).toContain("a1");
  });

  it("moves between views with back and forward", async () => {
    renderApp();
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    open("Settings");
    await travel(() => window.history.back());
    expect(currentPage()).toBe("Active Runs");
    expect(crumbs()).toContain("a1");
    await travel(() => window.history.back());
    expect(window.location.hash).toBe("#/active-runs");
    expect(crumbs()).not.toContain("a1");
    await travel(() => window.history.forward());
    await travel(() => window.history.forward());
    expect(currentPage()).toBe("Settings");
    expect(crumbs()).toContain("a1");
  });

  it("keeps the node through back and forward", async () => {
    window.history.replaceState(null, "", "#/active-runs?run=a1&node=n1");
    renderApp();
    open("Settings");
    fireEvent.click(await screen.findByRole("button", { name: "Active Runs" }));
    open("Methods");
    await travel(() => window.history.back());
    await travel(() => window.history.back());
    await travel(() => window.history.back());
    expect(crumbs()).toContain("n1");
  });

  it("ignores a fragment that is not a view", () => {
    window.history.replaceState(null, "", "#/active-runs?run=a1&node=n1");
    renderApp();
    act(() => {
      window.history.replaceState(null, "", "#lean-line-3");
      window.dispatchEvent(new Event("hashchange"));
    });
    expect(window.location.hash).toBe("#/active-runs?run=a1&node=n1");
    expect(crumbs()).toContain("n1");
  });

  it("adds no history entry when it mounts", () => {
    window.history.replaceState(null, "", "#/nowhere");
    const entries = window.history.length;
    renderApp();
    expect(window.location.hash).toBe("#/active-runs");
    expect(window.history.length).toBe(entries);
  });

  it("adds no history entry for another node", () => {
    window.history.replaceState(null, "", "#/active-runs?run=a1&node=n1");
    renderApp();
    const entries = window.history.length;
    fireEvent.click(screen.getByRole("button", { name: "Auswahl aufheben" }));
    expect(window.location.hash).toBe("#/active-runs?run=a1");
    expect(window.history.length).toBe(entries);
  });

  it("follows a typed address and puts it into canonical form", () => {
    renderApp();
    act(() => {
      window.history.replaceState(null, "", "#/nowhere?run=a1");
      window.dispatchEvent(new Event("hashchange"));
    });
    expect(window.location.hash).toBe("#/active-runs?run=a1");
    expect(crumbs()).toContain("a1");
  });
});
