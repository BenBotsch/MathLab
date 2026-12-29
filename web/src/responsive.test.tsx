import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { App } from "./App";
import { Workspace } from "./components/Workspace";
import { BREAKPOINTS } from "./theme/tokens";
import { viewportFor } from "./viewport";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

const noRuns: typeof fetch = async () =>
  new Response(JSON.stringify({ runs: [] }), { status: 200 });

const desktop = window.innerWidth;
const setWidth = (width: number) =>
  act(() => {
    window.innerWidth = width;
    window.dispatchEvent(new Event("resize"));
  });

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  window.innerWidth = desktop;
});

const nav = () => screen.queryByRole("navigation", { name: "Hauptnavigation" });
const zone = (name: string) => screen.queryByRole("region", { name });
const toggle = (name: string) => screen.getByRole("button", { name });

function renderWorkspace() {
  render(
    <Workspace
      agents={<p>agents</p>}
      canvas={<p>canvas</p>}
      inspector={<p>inspector</p>}
      timeline={<p>timeline</p>}
    />,
  );
}

beforeAll(() => loadViews("#/active-runs?run=a1&tab=graph"), LOAD_HOOK_MS);

describe("breakpoints", () => {
  it("are the tokens 1280, 1024 and 768", () => {
    expect(BREAKPOINTS).toEqual({ full: 1280, columns: 1024, rail: 768 });
    expect([1280, 1279, 1024, 1023, 768, 767].map(viewportFor)).toEqual([
      "full",
      "rail",
      "rail",
      "compact",
      "compact",
      "phone",
    ]);
  });
});

describe("navigation", () => {
  it("is full, then an icon rail with the same names, then a drawer", () => {
    render(<App fetchFn={noRuns} />);
    expect(nav()?.hasAttribute("data-rail")).toBe(false);
    for (const width of [1279, 768]) {
      setWidth(width);
      expect(nav()?.hasAttribute("data-rail")).toBe(true);
      expect(toggle("Active Runs").textContent).toContain("Active Runs");
      expect(screen.queryByRole("button", { name: "Navigation" })).toBeNull();
    }
    setWidth(767);
    expect(nav()).toBeNull();
    expect(toggle("Navigation").getAttribute("aria-expanded")).toBe("false");
  });

  it("opens as a drawer, takes the focus and closes with Escape", () => {
    window.innerWidth = 375;
    render(<App fetchFn={noRuns} />);
    const button = toggle("Navigation");
    fireEvent.click(button);
    expect(document.activeElement).toBe(toggle("Active Runs"));
    expect(screen.getByRole("main").hasAttribute("inert")).toBe(true);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(nav()).toBeNull();
    expect(document.activeElement).toBe(button);
    expect(screen.getByRole("main").hasAttribute("inert")).toBe(false);
  });

  it("closes the drawer after a page was chosen", () => {
    window.innerWidth = 375;
    render(<App fetchFn={noRuns} />);
    fireEvent.click(toggle("Navigation"));
    fireEvent.click(toggle("Workflows (geplant)"));
    expect(nav()).toBeNull();
    expect(screen.getByRole("heading", { name: "Workflows" })).toBeTruthy();
  });
});

describe("run panels", () => {
  it("open as one overlay at a time below 1024 px and leave the layout alone", () => {
    window.innerWidth = 1023;
    renderWorkspace();
    const stored = localStorage.getItem("mathlab.layout");
    expect(zone("Agent Explorer")).toBeNull();
    expect(zone("Detail Inspector")).toBeNull();
    expect(zone("Timeline & Console")).not.toBeNull();

    fireEvent.click(toggle("Agent Explorer"));
    expect(zone("Agent Explorer")?.hasAttribute("data-overlay")).toBe(true);
    expect(
      screen.queryByRole("separator", { name: "Breite Agent Explorer" }),
    ).toBeNull();
    fireEvent.click(toggle("Detail Inspector"));
    expect(zone("Agent Explorer")).toBeNull();
    fireEvent.keyDown(zone("Detail Inspector")!, { key: "Escape" });
    expect(zone("Detail Inspector")).toBeNull();
    expect(localStorage.getItem("mathlab.layout")).toBe(stored);
  });

  it("stay open when Escape closes the navigation drawer above them", () => {
    window.innerWidth = 375;
    render(
      <main inert>
        <Workspace agents="A" canvas="C" inspector="I" timeline="T" />
      </main>,
    );
    fireEvent.click(toggle("Detail Inspector"));
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(zone("Detail Inspector")).not.toBeNull();
  });

  it("are columns again from 1024 px", () => {
    window.innerWidth = 1023;
    renderWorkspace();
    setWidth(1024);
    for (const name of ["Agent Explorer", "Detail Inspector"])
      expect(zone(name)?.hasAttribute("data-overlay")).toBe(false);
  });

  it("start with a collapsed timeline on a phone", () => {
    window.innerWidth = 767;
    renderWorkspace();
    expect(zone("Timeline & Console")).toBeNull();
    fireEvent.click(toggle("Timeline & Console"));
    expect(zone("Timeline & Console")).not.toBeNull();
    setWidth(768);
    expect(zone("Timeline & Console")).not.toBeNull();
  });
});
