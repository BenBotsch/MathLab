import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { importedFiles, readStylesheet } from "./readStylesheet";

describe("split stylesheet (F-26.21)", () => {
  it("imports every area file exactly once, base first", () => {
    const files = readdirSync(resolve(process.cwd(), "src/styles")).filter(
      (f) => f.endsWith(".css"),
    );
    expect([...importedFiles()].sort()).toEqual(files.sort());
    expect(importedFiles()[0]).toBe("base.css");
  });

  it("keeps rules out of the index", () => {
    const index = readFileSync(
      resolve(process.cwd(), "src/styles.css"),
      "utf-8",
    );
    const rest = index
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/^@import .*;$/gm, "");
    expect(rest.trim()).toBe("");
  });

  it("is read by the tests with all imports inlined", () => {
    expect(readStylesheet()).not.toContain("@import");
  });
});
