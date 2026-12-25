import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { NODE_STATUSES } from "../theme/tokens";
import { NodeStatusBadge, STATUS_LABEL } from "./NodeStatusBadge";

afterEach(cleanup);

describe("NodeStatusBadge", () => {
  it("covers every node status of UI §4.3", () => {
    expect(Object.keys(STATUS_LABEL).sort()).toEqual([...NODE_STATUSES].sort());
  });

  it("tells every status apart without colour, by label and by icon", () => {
    const labels = new Set<string>();
    const icons = new Set<string>();
    for (const status of NODE_STATUSES) {
      const { container, unmount } = render(
        <NodeStatusBadge status={status} />,
      );
      const badge = container.querySelector(".status-badge");
      const svg = container.querySelector("svg");
      expect(badge?.getAttribute("data-status")).toBe(status);
      expect(svg?.getAttribute("aria-hidden")).toBe("true");
      labels.add(badge?.textContent ?? "");
      icons.add(svg?.innerHTML ?? "");
      unmount();
    }
    expect(labels.size).toBe(NODE_STATUSES.length);
    expect(icons.size).toBe(NODE_STATUSES.length);
    expect(labels.has("")).toBe(false);
  });

  it("exposes the label as accessible text", () => {
    const { getByText } = render(<NodeStatusBadge status="REFUTED" />);
    expect(getByText("Widerlegt")).toBeTruthy();
  });
});
