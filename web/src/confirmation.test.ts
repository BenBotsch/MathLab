import { describe, expect, it } from "vitest";
import { confirmationText } from "./confirmation";

describe("confirmation rules", () => {
  it("asks before a stop, not before pause or resume", () => {
    expect(confirmationText({ kind: "command", type: "run.stop" })).toContain(
      "stoppen",
    );
    expect(confirmationText({ kind: "command", type: "run.pause" })).toBeNull();
    expect(
      confirmationText({ kind: "command", type: "run.resume" }),
    ).toBeNull();
  });

  it("asks before a large budget increase only", () => {
    expect(
      confirmationText({ kind: "budget", current: 100, requested: 200 }),
    ).toContain("100 auf 200");
    expect(
      confirmationText({ kind: "budget", current: 100, requested: 199 }),
    ).toBeNull();
    expect(
      confirmationText({ kind: "budget", current: 100, requested: 50 }),
    ).toBeNull();
    expect(
      confirmationText({ kind: "budget", current: 0, requested: 10 }),
    ).not.toBeNull();
  });

  it("asks before an action on several targets", () => {
    expect(confirmationText({ kind: "bulk", count: 3 })).toContain("3 Ziele");
    expect(confirmationText({ kind: "bulk", count: 1 })).toBeNull();
  });
});
