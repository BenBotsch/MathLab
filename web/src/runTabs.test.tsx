import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "./App";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

/** Backend with one run; every other read fails, which the views report on their own. */
const backend: typeof fetch = async (input) =>
  String(input).endsWith("/runs")
    ? new Response(
        JSON.stringify({
          runs: [
            { run_id: "a1", title: "a1", status: "RUNNING", last_sequence: 1 },
          ],
        }),
      )
    : new Response(JSON.stringify({ error: "x", message: "y" }), {
        status: 404,
      });

const tab = (name: string) => screen.getByRole("tab", { name });
const selected = () =>
  screen
    .getAllByRole("tab")
    .filter(
      (t) =>
        t.getAttribute("aria-selected") === "true" && t.id.startsWith("run-"),
    )
    .map((t) => t.textContent);
const press = (name: string, key: string) =>
  fireEvent.keyDown(tab(name), { key });
const panel = (id: string) => document.getElementById(`run-panel-${id}`);

const openRun = (hash = "#/active-runs?run=a1") => {
  window.history.replaceState(null, "", hash);
  render(<App fetchFn={backend} />);
};

afterEach(cleanup);

beforeAll(() => loadViews("#/active-runs?run=a1&tab=graph"), LOAD_HOOK_MS);

describe("run view tabs (F-15.32)", () => {
  it("starts with the overview and switches by mouse", () => {
    openRun();
    expect(selected()).toEqual(["Überblick"]);
    expect(panel("graph")?.hidden).toBe(true);
    expect(panel("graph")?.childElementCount).toBe(0);
    fireEvent.click(tab("Metriken"));
    expect(selected()).toEqual(["Metriken"]);
    expect(panel("metrics")?.hidden).toBe(false);
    expect(panel("overview")?.hidden).toBe(true);
    // An opened panel stays mounted, so its filters and zoom survive.
    const overview = panel("overview")?.firstElementChild;
    expect(overview).toBeTruthy();
    fireEvent.click(tab("Überblick"));
    expect(panel("overview")?.firstElementChild).toBe(overview);
  });

  it("loads the run for the header whatever tab is open", () => {
    openRun("#/active-runs?run=a1&tab=metrics");
    expect(panel("overview")?.childElementCount).toBeGreaterThan(0);
  });

  it("leaves modified arrow keys to the browser", () => {
    openRun();
    fireEvent.keyDown(tab("Überblick"), { key: "ArrowRight", altKey: true });
    expect(selected()).toEqual(["Überblick"]);
  });

  it("switches and moves the focus by keyboard", () => {
    openRun();
    for (const [from, key, to] of [
      ["Überblick", "ArrowRight", "Beweisgraph"],
      ["Beweisgraph", "End", "Metriken"],
      ["Metriken", "ArrowRight", "Überblick"],
      ["Überblick", "ArrowLeft", "Metriken"],
      ["Metriken", "Home", "Überblick"],
    ] as const) {
      press(from, key);
      expect(selected()).toEqual([to]);
      expect(document.activeElement).toBe(tab(to));
      expect(tab(to).tabIndex).toBe(0);
      expect(tab(from).tabIndex).toBe(-1);
    }
  });

  it("writes the tab into the URL without a history entry and restores it", () => {
    openRun();
    const entries = window.history.length;
    fireEvent.click(tab("Beweisgraph"));
    expect(window.location.hash).toBe("#/active-runs?run=a1&tab=graph");
    expect(window.history.length).toBe(entries);
    cleanup();
    render(<App fetchFn={backend} />);
    expect(selected()).toEqual(["Beweisgraph"]);
  });

  it("follows a typed address; an unknown tab becomes the overview", () => {
    openRun("#/active-runs?run=a1&tab=metrics");
    expect(selected()).toEqual(["Metriken"]);
    act(() => {
      window.history.replaceState(null, "", "#/active-runs?run=a1&tab=nope");
      window.dispatchEvent(new Event("hashchange"));
    });
    expect(selected()).toEqual(["Überblick"]);
    expect(window.location.hash).toBe("#/active-runs?run=a1");
  });
});
