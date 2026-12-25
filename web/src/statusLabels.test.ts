import { describe, expect, it } from "vitest";
import { AGENT_STATUS_LABEL } from "./agents";
import {
  labelOf,
  resultStatusLabel,
  RUN_STATUS_LABEL,
  VERIFICATION_STATUS_LABEL,
} from "./statusLabels";

describe("status labels (F-15.30)", () => {
  it("uses the same word for the same state of a run and an agent", () => {
    for (const status of [
      "RUNNING",
      "PAUSED",
      "FAILED",
      "CANCELLED",
    ] as const) {
      expect(AGENT_STATUS_LABEL[status]).toBe(RUN_STATUS_LABEL[status]);
    }
    expect(AGENT_STATUS_LABEL.FINISHED).toBe(RUN_STATUS_LABEL.COMPLETED);
    expect(resultStatusLabel("FAILURE")).toBe(RUN_STATUS_LABEL.FAILED);
  });

  it("shows an unknown value as it is", () => {
    expect(labelOf(VERIFICATION_STATUS_LABEL, "STALE")).toBe("STALE");
    expect(labelOf(VERIFICATION_STATUS_LABEL, "toString")).toBe("toString");
    expect(resultStatusLabel("constructor")).toBe("constructor");
  });
});
