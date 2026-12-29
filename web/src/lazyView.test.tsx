import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { Suspense } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Latex } from "./components/Latex";
import { lazyView } from "./lazyView";
import { LOAD_HOOK_MS, LOAD_MS } from "./testViews";

vi.setConfig({ testTimeout: LOAD_HOOK_MS });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.resetModules();
  vi.doUnmock("./components/KatexFormula");
  vi.doUnmock("./components/ProofGraph");
});

describe("views loaded on demand (F-26.23)", () => {
  it("says that a page is loading and then shows it", async () => {
    window.history.replaceState(null, "", "#/settings");
    const fetchFn: typeof fetch = async () =>
      new Response("{}", { status: 404 });
    render(<App fetchFn={fetchFn} />);
    expect(screen.getByText("Lade Ansicht …").getAttribute("role")).toBe(
      "status",
    );
    // The shell is there while the page loads.
    expect(
      screen.getByRole("navigation", { name: "Hauptnavigation" }),
    ).toBeTruthy();
    await vi.waitFor(
      () => expect(screen.queryByText("Lade Ansicht …")).toBeNull(),
      LOAD_MS,
    );
    expect(screen.queryByText(/konnte nicht geladen werden/)).toBeNull();
  });

  it("offers to load the page again when the code cannot be loaded", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const View = lazyView(() => Promise.reject(new TypeError("gone")));
    render(
      <ErrorBoundary label="Settings">
        <Suspense fallback="…">
          <View />
        </Suspense>
      </ErrorBoundary>,
    );
    expect(
      await screen.findByText("Settings konnte nicht geladen werden."),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Seite neu laden" }),
    ).toBeTruthy();
    // Trying again in place cannot help: React keeps the failed load.
    expect(
      screen.queryByRole("button", { name: "Erneut versuchen" }),
    ).toBeNull();
  });

  it("keeps header and tabs of the run when the graph cannot be loaded", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.resetModules();
    vi.doMock("./components/ProofGraph", () => {
      throw new Error("gone");
    });
    window.history.replaceState(null, "", "#/active-runs?run=a1&tab=graph");
    const fetchFn: typeof fetch = async () =>
      new Response("{}", { status: 404 });
    const fresh = await import("./App");
    render(<fresh.App fetchFn={fetchFn} />);
    await vi.waitFor(
      () => screen.getByText("Der Beweisgraph konnte nicht geladen werden."),
      LOAD_MS,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Metriken" }));
    expect(window.location.hash).toBe("#/active-runs?run=a1&tab=metrics");
    expect(screen.queryByText(/^Die Run-Ansicht/)).toBeNull();
  });

  it("shows the LaTeX source until KaTeX is loaded", async () => {
    const { container } = render(<Latex source="x^2" />);
    expect(container.querySelector("code")?.textContent).toBe("x^2");
    await vi.waitFor(
      () => expect(container.querySelector(".katex")).not.toBeNull(),
      LOAD_MS,
    );
    expect(container.querySelector("code")).toBeNull();
  });

  it("keeps the LaTeX source when KaTeX cannot be loaded", async () => {
    vi.resetModules();
    const failed = vi.fn(() => {
      throw new Error("gone");
    });
    vi.doMock("./components/KatexFormula", failed);
    const fresh = await import("./components/Latex");
    const { container } = render(<fresh.Latex source="x^2" />);
    await vi.waitFor(() => expect(failed).toHaveBeenCalled());
    await vi.dynamicImportSettled();
    expect(container.querySelector("code")?.textContent).toBe("x^2");
    expect(container.querySelector(".katex")).toBeNull();
  });
});

/** Files and packages that `entry` loads at once, following its static value imports. */
function staticImports(entry: string): Set<string> {
  const seen = new Set<string>();
  const visit = (file: string) => {
    if (seen.has(file)) return;
    seen.add(file);
    const code = readFileSync(file, "utf8");
    const imports = code.matchAll(
      /^(?:import|export)\s+(?!type\b)(?:[^;"]*?\sfrom\s+)?"([^"]+)";/gm,
    );
    for (const [, name = ""] of imports) {
      if (!name.startsWith(".")) seen.add(name);
      else if (!name.endsWith(".css")) {
        const path = join(dirname(file), name);
        const folder = readdirSync(dirname(path));
        const base = path.slice(dirname(path).length + 1);
        const found = [`${base}.tsx`, `${base}.ts`].find((f) =>
          folder.includes(f),
        );
        if (!found) throw new Error(`${file}: ${name} not found`);
        visit(join(dirname(path), found));
      }
    }
  };
  visit(entry);
  return seen;
}

describe("what the start of the client loads (F-26.23)", () => {
  const loaded = [...staticImports(join("src", "main.tsx"))];

  it("leaves out graph library, KaTeX and every page", () => {
    expect(loaded).toContain(join("src", "pages.tsx"));
    expect(loaded).toContain("react");
    expect(loaded.filter((name) => /^(@xyflow|katex)/.test(name))).toEqual([]);
    const pages = [
      ...readFileSync(join("src", "pages.tsx"), "utf8").matchAll(
        /import\("\.\/components\/(\w+)"\)/g,
      ),
    ].map(([, name]) => join("src", "components", `${name}.tsx`));
    expect(pages.length).toBeGreaterThan(10);
    expect(loaded.filter((name) => pages.includes(name))).toEqual([]);
  });
});
