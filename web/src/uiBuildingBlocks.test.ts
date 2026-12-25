import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * The views build buttons, fields, panels, tables and empty or failed states only from
 * `components/ui/` (F-26.20).
 */
const sources = readdirSync(__dirname, { recursive: true, encoding: "utf-8" })
  .map((name) => name.replaceAll("\\", "/"))
  .filter((name) => name.endsWith(".tsx") && !name.endsWith(".test.tsx"))
  .filter((name) => !name.startsWith("components/ui/"))
  .map((name) => ({
    name,
    text: readFileSync(join(__dirname, name), "utf-8"),
  }));

/** Words with which a paragraph says that there is nothing to show. */
const NOTHING = String.raw`(?:Keine?[nrms]?|keine weitere|ist leer|noch nicht umgesetzt)\b`;

const HAND_BUILT: readonly [string, RegExp][] = [
  ["a button", /<button\b/],
  ["a field", /<label\b/],
  ["a table", /<table\b/],
  ["a failed state", /role="alert"/],
  [
    "a panel",
    /<section\b[^>]*aria-label=(?:"[^"]*"|\{[^}]*\})[^>]*>\s*<h[2-5]>/,
  ],
  [
    "an empty state",
    new RegExp(String.raw`<p(?: className="placeholder")?>[^<]*?\b${NOTHING}`),
  ],
  ["an empty state from a property", /<p\b[^>]*>\s*\{empty\}/],
];

describe("UI building blocks", () => {
  it("finds the sources", () => {
    expect(sources.length).toBeGreaterThan(50);
  });

  it.each(HAND_BUILT)("no view builds %s by hand", (_, pattern) => {
    const offenders = sources.filter((s) => pattern.test(s.text));
    expect(offenders.map((s) => s.name)).toEqual([]);
  });
});
