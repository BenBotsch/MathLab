import { describe, expect, it } from "vitest";
import { compactNode } from "./detailLevel";

describe("compactNode", () => {
  it("is compact in Overview, full in Inspect and follows the zoom in Explore", () => {
    expect(compactNode("overview", false)).toBe(true);
    expect(compactNode("inspect", true)).toBe(false);
    expect(compactNode("explore", true)).toBe(true);
    expect(compactNode("explore", false)).toBe(false);
  });
});
