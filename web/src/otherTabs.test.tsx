import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "./App";
import { Timeline } from "./components/Timeline";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

/** A run without events and a stream that stays open; every other read fails. */
const backend: typeof fetch = async (input) => {
  const { pathname } = new URL(String(input), "http://x");
  if (pathname.endsWith("/stream")) return new Promise<Response>(() => {});
  return pathname.endsWith("/events")
    ? new Response("[]")
    : new Response(JSON.stringify({ error: "x", message: "y" }), {
        status: 404,
      });
};

const tab = (name: string) => screen.getByRole("tab", { name });
const press = (name: string, key: string) =>
  fireEvent.keyDown(tab(name), { key });
const expectSelected = (to: string, other: string, prefix: string) => {
  expect(tab(to).getAttribute("aria-selected")).toBe("true");
  expect(tab(other).getAttribute("aria-selected")).toBe("false");
  expect(document.activeElement).toBe(tab(to));
  expect(tab(to).tabIndex).toBe(0);
  expect(tab(other).tabIndex).toBe(-1);
  const panel = document.getElementById(
    tab(to).getAttribute("aria-controls") ?? "",
  );
  expect(panel?.id.startsWith(`${prefix}-panel-`)).toBe(true);
  expect(panel?.getAttribute("aria-labelledby")).toBe(tab(to).id);
  expect(panel?.hidden).toBe(false);
};
/** Every key from every end of the strip; `names` in the order of the tabs. */
const walk = (names: readonly string[], prefix: string) => {
  const first = names[0]!;
  const last = names.at(-1)!;
  const steps: [string, string, string][] = [
    ...names
      .slice(1)
      .map((to, i): [string, string, string] => [names[i]!, "ArrowRight", to]),
    [last, "ArrowRight", first],
    [first, "ArrowLeft", last],
    [last, "Home", first],
    [first, "End", last],
  ];
  for (const [from, key, to] of steps) {
    press(from, key);
    expectSelected(to, from, prefix);
  }
};

const open = (hash: string) => {
  window.history.replaceState(null, "", hash);
  render(<App fetchFn={backend} />);
};

/** Go back and wait for the browser to report it. */
const back = () =>
  act(
    () =>
      new Promise<void>((resolve) => {
        window.addEventListener("popstate", () => resolve(), { once: true });
        window.history.back();
      }),
  );

afterEach(cleanup);

beforeAll(
  () => loadViews("#/experiments", "#/settings", "#/methods"),
  LOAD_HOOK_MS,
);

describe("other tab strips (F-15.34)", () => {
  it("moves through the laboratory tabs by keyboard", () => {
    open("#/experiments");
    walk(["Versuche", "Symbolik", "Studien und Gegenbeispiele"], "laboratory");
  });

  it("moves through the lower zone by keyboard", async () => {
    render(<Timeline runId="run-1" fetchFn={backend} retryMs={60_000} />);
    await screen.findByRole("tabpanel");
    walk(["Timeline", "Console"], "timeline");
  });

  it("points each lower-zone tab at a panel while the run loads", () => {
    const pending: typeof fetch = () => new Promise<Response>(() => {});
    render(<Timeline runId="run-1" fetchFn={pending} />);
    for (const name of ["Timeline", "Console"]) {
      const id = tab(name).getAttribute("aria-controls") ?? "";
      expect(document.getElementById(id)).not.toBeNull();
    }
  });

  it("ignores the laboratory tab in the address of another page", () => {
    open("#/settings?lab=symbolic");
    expect(window.location.hash).toBe("#/settings");
    fireEvent.click(screen.getByRole("button", { name: "Experiments" }));
    expect(tab("Versuche").getAttribute("aria-selected")).toBe("true");
  });

  it("puts the laboratory tab into the URL without a history entry", () => {
    open("#/experiments");
    const entries = window.history.length;
    fireEvent.click(tab("Symbolik"));
    expect(window.location.hash).toBe("#/experiments?lab=symbolic");
    fireEvent.click(tab("Versuche"));
    expect(window.location.hash).toBe("#/experiments");
    expect(window.history.length).toBe(entries);
  });

  it("keeps the laboratory tab across pages without naming it there", async () => {
    open("#/experiments?lab=symbolic");
    const nav = within(
      screen.getByRole("navigation", { name: "Hauptnavigation" }),
    );
    fireEvent.click(nav.getByRole("button", { name: "Settings" }));
    expect(window.location.hash).toBe("#/settings");
    await back();
    expect(window.location.hash).toBe("#/experiments?lab=symbolic");
    // Back onto a page that does not name the tab leaves it alone.
    fireEvent.click(nav.getByRole("button", { name: "Settings" }));
    fireEvent.click(nav.getByRole("button", { name: "Methods" }));
    await back();
    expect(window.location.hash).toBe("#/settings");
    fireEvent.click(nav.getByRole("button", { name: "Experiments" }));
    expect(tab("Symbolik").getAttribute("aria-selected")).toBe("true");
  });

  it("restores the laboratory tab from the URL and follows a typed address", () => {
    open("#/experiments?lab=symbolic");
    expect(tab("Symbolik").getAttribute("aria-selected")).toBe("true");
    act(() => {
      window.history.replaceState(null, "", "#/experiments?lab=nothing");
      window.dispatchEvent(new Event("hashchange"));
    });
    expect(tab("Versuche").getAttribute("aria-selected")).toBe("true");
    expect(window.location.hash).toBe("#/experiments");
    act(() => {
      window.history.replaceState(null, "", "#/experiments?lab=symbolic");
      window.dispatchEvent(new Event("hashchange"));
    });
    expect(tab("Symbolik").getAttribute("aria-selected")).toBe("true");
  });
});
