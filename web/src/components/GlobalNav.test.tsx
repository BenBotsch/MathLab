import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { App } from "../App";
import { NAVIGATION } from "../navigation";

afterEach(cleanup);

const noRuns: typeof fetch = async () =>
  new Response(JSON.stringify({ runs: [] }), { status: 200 });

/** UI §2.2, plus the main page Research Reports of §2.1 (F-21.08). */
const UI_2_2 = {
  Research: [
    "Overview",
    "Active Runs",
    "Problems",
    "Proof Explorer",
    "Research Reports",
  ],
  Knowledge: ["Theorems & Lemmas", "Knowledge Graph", "Methods"],
  Laboratory: ["Experiments", "Simulation", "Models & Benchmarks"],
  System: ["Agents", "Workflows", "Settings"],
};

describe("global navigation", () => {
  it("has exactly the groups and entries of UI §2.2 in order", () => {
    const actual = Object.fromEntries(
      NAVIGATION.map((g) => [g.label, g.entries.map((e) => e.label)]),
    );
    expect(actual).toEqual(UI_2_2);
    const ids = NAVIGATION.flatMap((g) => g.entries.map((e) => e.id));
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("renders every entry and opens Active Runs", async () => {
    render(<App fetchFn={noRuns} />);
    const nav = screen.getByRole("navigation", { name: "Hauptnavigation" });
    for (const [group, entries] of Object.entries(UI_2_2)) {
      expect(nav.textContent).toContain(group);
      for (const label of entries) {
        expect(
          screen.getByRole("button", {
            name: new RegExp(`^${label}`),
          }),
        ).toBeTruthy();
      }
    }
    expect(screen.getByRole("button", { current: "page" }).textContent).toBe(
      "Active Runs",
    );
    expect(await screen.findByText("Keine Runs vorhanden.")).toBeTruthy();
  });

  it("marks unimplemented pages in the navigation and in the workspace", () => {
    render(<App fetchFn={noRuns} />);
    const workflows = screen.getByRole("button", {
      name: "Workflows (geplant)",
    });
    fireEvent.click(workflows);
    expect(workflows.getAttribute("aria-current")).toBe("page");
    expect(
      screen.getByText("Diese Ansicht ist noch nicht umgesetzt."),
    ).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Workflows" })).toBeTruthy();
  });

  it("keeps the navigation unchanged when the page changes", () => {
    render(<App fetchFn={noRuns} />);
    const before = screen.getByRole("navigation", {
      name: "Hauptnavigation",
    }).textContent;
    fireEvent.click(
      screen.getByRole("button", { name: "Workflows (geplant)" }),
    );
    expect(
      screen.getByRole("navigation", { name: "Hauptnavigation" }).textContent,
    ).toBe(before);
  });
});
