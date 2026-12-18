// Components follow the width of their panel (F-15.18). jsdom has no layout engine, so the
// stylesheet is checked as text and the measuring of the virtual list with a stub observer.

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VirtualList } from "./components/VirtualList";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const css = readFileSync(
  resolve(process.cwd(), "src/styles.css"),
  "utf8",
).replace(/\/\*[\s\S]*?\*\//g, "");

/** `property: value` pairs of every declaration with the selector it belongs to. */
function declarations(property: string): { selector: string; value: string }[] {
  const found: { selector: string; value: string }[] = [];
  const rule = /([^{}]+)\{([^{}]*)\}/g;
  for (const m of css.matchAll(rule)) {
    for (const d of (m[2] ?? "").split(";")) {
      const [name, ...rest] = d.split(":");
      if (name?.trim() === property)
        found.push({
          selector: (m[1] ?? "").trim().replace(/\s+/g, " "),
          value: rest.join(":").replace(/\s+/g, " ").trim(),
        });
    }
  }
  return found;
}

const LENGTH = /(^|[\s(,])-?\d*\.?\d+(rem|px|em|ch)(?=[\s),]|$)/;

describe("fixed column widths in the stylesheet", () => {
  it("never give a column a bare length that can overflow a narrow panel", () => {
    const offenders = declarations("grid-template-columns").filter(
      ({ value }) => {
        // A length is safe only as a track minimum of 0 or inside min(100%, …).
        const tracks = value
          .replace(/minmax\(\s*0\s*,[^)]*\)/g, "")
          .replace(/min\(\s*100%\s*,[^)]*\)/g, "");
        return LENGTH.test(tracks);
      },
    );
    expect(offenders).toEqual([]);
  });

  it("keeps the rows of timeline and console shrinkable", () => {
    const row = declarations("grid-template-columns").find(
      (d) => d.selector === ".timeline-row",
    );
    const entry = declarations("grid-template-columns").find(
      (d) => d.selector === ".console-entry",
    );
    expect(row?.value).toMatch(/^(minmax\(0, [^)]+\) ?)+$/);
    expect(entry?.value).toContain("minmax(0, 1fr)");
  });
});

describe("panels as containers", () => {
  it("makes zones and workspace size containers named panel", () => {
    const rule = declarations("container").find((d) =>
      d.selector.includes(".zone"),
    );
    expect(rule?.selector).toContain(".workspace");
    expect(rule?.value).toBe("panel / inline-size");
  });

  it("adapts agent cards and status cards below 24rem", () => {
    expect(css).toMatch(
      /@container panel \(max-width: 24rem\)[\s\S]*\.agent-card dl/,
    );
    expect(css).toMatch(
      /@container panel \(max-width: 24rem\)[\s\S]*\.card \{/,
    );
  });
});

describe("stacked rows of the virtual list", () => {
  function stubObserver(width: number) {
    let notify: () => void = () => undefined;
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(cb: () => void) {
          notify = cb;
        }
        observe() {}
        disconnect() {}
      },
    );
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(
      () => width,
    );
    return {
      resize(next: number) {
        width = next;
        act(() => notify());
      },
    };
  }

  const list = () => (
    <VirtualList
      items={["a", "b"]}
      rowHeight={28}
      stacked={{ below: 704, rowHeight: 56 }}
      label="Zeilen"
      itemKey={(i) => i}
      renderRow={(i) => <span>{i}</span>}
    />
  );

  it("stacks rows below the width and restores them above it", () => {
    const observer = stubObserver(500);
    render(list());
    const box = screen.getByRole("list", { name: "Zeilen" });
    expect(box.getAttribute("data-stacked")).toBe("true");
    expect(screen.getAllByRole("listitem")[0]?.style.height).toBe("56px");
    observer.resize(900);
    expect(box.hasAttribute("data-stacked")).toBe(false);
    expect(screen.getAllByRole("listitem")[0]?.style.height).toBe("28px");
  });

  it("keeps normal rows when the width is unknown", () => {
    render(list());
    const box = screen.getByRole("list", { name: "Zeilen" });
    expect(box.hasAttribute("data-stacked")).toBe(false);
    expect(screen.getAllByRole("listitem")[0]?.style.height).toBe("28px");
  });
});
