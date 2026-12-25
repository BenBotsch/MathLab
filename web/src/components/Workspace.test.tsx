import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import {
  canvasShare,
  DEFAULT_LAYOUT,
  fitLayout,
  MIN_CANVAS_PX,
  gridTemplate,
  LIMITS,
  loadLayout,
  saveLayout,
} from "../layout";
import { navWidth } from "../viewport";
import { Workspace } from "./Workspace";

const NAV_PX = navWidth("full");

/**
 * Gives the workspace the width it has in a window of `width` pixels with the full navigation.
 * The window itself stays wide, so the panels are columns (F-15.07), not overlays (F-15.17).
 */
function resizeWorkspace(width: number) {
  Object.defineProperty(HTMLElement.prototype, "clientWidth", {
    configurable: true,
    get: () => width - NAV_PX,
  });
  act(() => {
    globalThis.dispatchEvent(new Event("resize"));
  });
}

function restoreWorkspaceWidth() {
  Reflect.deleteProperty(HTMLElement.prototype, "clientWidth");
}

// jsdom has no PointerEvent; a MouseEvent carries the coordinates the handle reads.
if (typeof globalThis.PointerEvent === "undefined") {
  globalThis.PointerEvent = class extends MouseEvent {
    readonly pointerId: number;
    constructor(type: string, init: PointerEventInit = {}) {
      super(type, init);
      this.pointerId = init.pointerId ?? 0;
    }
  } as unknown as typeof PointerEvent;
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const ZONES = [
  "Agent Explorer",
  "Research Canvas",
  "Detail Inspector",
  "Timeline & Console",
];

function renderWorkspace() {
  return render(
    <Workspace
      agents={<p>agents</p>}
      canvas={<p>canvas</p>}
      inspector={<p>inspector</p>}
      timeline={<p>timeline</p>}
    />,
  );
}

const zone = (name: string) => screen.queryByRole("region", { name });
const handle = (name: string) => screen.getByRole("separator", { name });

describe("layout model", () => {
  it("gives the canvas 50 to 60 percent of the width by default", () => {
    expect(canvasShare(DEFAULT_LAYOUT)).toBeGreaterThanOrEqual(50);
    expect(canvasShare(DEFAULT_LAYOUT)).toBeLessThanOrEqual(60);
  });

  it("keeps the canvas the largest zone at the side limits", () => {
    const widest = {
      ...DEFAULT_LAYOUT,
      agentWidth: LIMITS.side.max,
      inspectorWidth: LIMITS.side.max,
    };
    expect(canvasShare(widest)).toBeGreaterThan(LIMITS.side.max);
  });

  it("drops collapsed panels and their handles from the grid", () => {
    const closed = {
      ...DEFAULT_LAYOUT,
      agentOpen: false,
      inspectorOpen: false,
      timelineOpen: false,
    };
    expect(gridTemplate(closed)).toEqual({
      columns: "0 0 1fr 0 0",
      rows: "auto 1fr 0 0",
    });
    expect(gridTemplate(DEFAULT_LAYOUT).columns).toBe(
      "20% var(--size-handle) 1fr var(--size-handle) 25%",
    );
  });

  it("repairs stored values that are broken or out of range", () => {
    localStorage.setItem("mathlab.layout", "{not json");
    expect(loadLayout()).toEqual(DEFAULT_LAYOUT);
    localStorage.setItem(
      "mathlab.layout",
      JSON.stringify({
        agentWidth: 99,
        timelineHeight: "x",
        inspectorOpen: false,
      }),
    );
    expect(loadLayout()).toEqual({
      ...DEFAULT_LAYOUT,
      agentWidth: LIMITS.side.max,
      inspectorOpen: false,
    });
  });

  it("survives blocked storage", () => {
    const blocked = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    } as unknown as Storage;
    expect(loadLayout(blocked)).toEqual(DEFAULT_LAYOUT);
    expect(() => saveLayout(DEFAULT_LAYOUT, blocked)).not.toThrow();
  });
});

describe("Workspace", () => {
  it("shows all zones of UI §3.1 with their resize handles", () => {
    renderWorkspace();
    for (const name of ZONES) expect(zone(name)).not.toBeNull();
    expect(screen.getAllByRole("separator")).toHaveLength(3);
  });

  it("collapses and reopens the side panels and the timeline", () => {
    renderWorkspace();
    for (const name of [
      "Agent Explorer",
      "Detail Inspector",
      "Timeline & Console",
    ]) {
      const toggle = screen.getByRole("button", { name });
      fireEvent.click(toggle);
      expect(zone(name)).toBeNull();
      expect(toggle.getAttribute("aria-pressed")).toBe("false");
      fireEvent.click(toggle);
      expect(zone(name)).not.toBeNull();
    }
    expect(zone("Research Canvas")).not.toBeNull();
  });

  it("resizes with the keyboard within the limits", () => {
    renderWorkspace();
    const agents = handle("Breite Agent Explorer");
    fireEvent.keyDown(agents, { key: "ArrowRight" });
    expect(agents.getAttribute("aria-valuenow")).toBe("22");
    for (let i = 0; i < 20; i++)
      fireEvent.keyDown(agents, { key: "ArrowRight" });
    expect(agents.getAttribute("aria-valuenow")).toBe(String(LIMITS.side.max));

    // The inspector grows to the left, the timeline upwards.
    const inspector = handle("Breite Detail Inspector");
    fireEvent.keyDown(inspector, { key: "ArrowLeft" });
    expect(inspector.getAttribute("aria-valuenow")).toBe("27");
    const timeline = handle("Höhe Timeline & Console");
    fireEvent.keyDown(timeline, { key: "ArrowUp" });
    expect(timeline.getAttribute("aria-valuenow")).toBe("34");
  });

  it("writes the grid template the stylesheet reads", () => {
    const { container } = renderWorkspace();
    const root = container.querySelector<HTMLElement>(".run-workspace");
    fireEvent.click(screen.getByRole("button", { name: "Agent Explorer" }));
    expect(root?.style.getPropertyValue("--workspace-columns")).toBe(
      "0 0 1fr var(--size-handle) 25%",
    );
  });

  it("keeps sizes and collapsed panels for the next visit", () => {
    const first = renderWorkspace();
    fireEvent.keyDown(handle("Breite Detail Inspector"), { key: "ArrowLeft" });
    fireEvent.click(screen.getByRole("button", { name: "Timeline & Console" }));
    first.unmount();

    renderWorkspace();
    expect(
      handle("Breite Detail Inspector").getAttribute("aria-valuenow"),
    ).toBe("27");
    expect(zone("Timeline & Console")).toBeNull();
  });
  it("resizes by dragging relative to the workspace size", () => {
    const { container } = renderWorkspace();
    const root = container.querySelector<HTMLElement>(".run-workspace");
    if (root === null) throw new Error("no workspace");
    root.getBoundingClientRect = () =>
      ({ width: 1000, height: 800 }) as DOMRect;
    const agents = handle("Breite Agent Explorer");
    fireEvent.pointerDown(agents, { clientX: 200, pointerId: 1 });
    fireEvent.pointerMove(agents, { clientX: 250, pointerId: 1 });
    expect(agents.getAttribute("aria-valuenow")).toBe("25");
    fireEvent.pointerUp(agents, { pointerId: 1 });
    fireEvent.pointerMove(agents, { clientX: 400, pointerId: 1 });
    expect(agents.getAttribute("aria-valuenow")).toBe("25");
  });
});

describe("Workspace in a narrow window (F-15.25)", () => {
  const resizeTo = resizeWorkspace;
  const stored = () => loadLayout();
  afterEach(restoreWorkspaceWidth);

  it("collapses without storing it and restores when wide again", () => {
    resizeTo(1600);
    renderWorkspace();
    resizeTo(700);
    expect(zone("Agent Explorer")).toBeNull();
    expect(zone("Detail Inspector")).toBeNull();
    expect(stored()).toEqual(DEFAULT_LAYOUT);
    resizeTo(1600);
    expect(zone("Agent Explorer")).not.toBeNull();
    expect(zone("Detail Inspector")).not.toBeNull();
  });

  it("keeps a panel the user closed closed", () => {
    resizeTo(1600);
    renderWorkspace();
    fireEvent.click(screen.getByRole("button", { name: "Detail Inspector" }));
    resizeTo(700);
    resizeTo(1600);
    expect(zone("Detail Inspector")).toBeNull();
    expect(stored().inspectorOpen).toBe(false);
  });

  it("lets the user reopen a collapsed panel until the window shrinks", () => {
    resizeTo(700);
    renderWorkspace();
    fireEvent.click(screen.getByRole("button", { name: "Detail Inspector" }));
    expect(zone("Detail Inspector")).not.toBeNull();
    resizeTo(720);
    expect(zone("Detail Inspector")).not.toBeNull();
    resizeTo(690);
    expect(zone("Detail Inspector")).toBeNull();
    expect(stored().inspectorOpen).toBe(true);
  });

  // 924 px of window leave 700 px of workspace: room for one side panel, not for both.
  it("gives back only what fits next to a reopened panel", () => {
    resizeTo(700);
    renderWorkspace();
    fireEvent.click(screen.getByRole("button", { name: "Detail Inspector" }));
    resizeTo(924);
    expect(zone("Detail Inspector")).not.toBeNull();
    expect(zone("Agent Explorer")).toBeNull();
    resizeTo(1600);
    expect(zone("Agent Explorer")).not.toBeNull();
  });

  it("gives back the agent explorer first", () => {
    resizeTo(700);
    renderWorkspace();
    resizeTo(924);
    expect(zone("Agent Explorer")).not.toBeNull();
    expect(zone("Detail Inspector")).toBeNull();
  });

  it("restores the panels after a reload in a wide window", () => {
    resizeTo(700);
    renderWorkspace();
    cleanup();
    resizeTo(1600);
    renderWorkspace();
    expect(zone("Agent Explorer")).not.toBeNull();
    expect(zone("Detail Inspector")).not.toBeNull();
  });

  it("stores closing a reopened panel", () => {
    resizeTo(700);
    renderWorkspace();
    const toggle = screen.getByRole("button", { name: "Detail Inspector" });
    fireEvent.click(toggle);
    fireEvent.click(toggle);
    resizeTo(1600);
    expect(zone("Detail Inspector")).toBeNull();
    expect(stored().inspectorOpen).toBe(false);
  });
});

describe("Workspace in replay", () => {
  afterEach(cleanup);

  it("marks every zone as a read-only replay", () => {
    render(
      <Workspace
        agents="A"
        canvas="C"
        inspector="I"
        timeline="T"
        replayAt={7}
      />,
    );
    expect(
      screen.getAllByText("Replay · Sequenz 7 · schreibgeschützt"),
    ).toHaveLength(4);
  });

  it("shows no replay mark live", () => {
    render(<Workspace agents="A" canvas="C" inspector="I" timeline="T" />);
    expect(screen.queryByText(/schreibgeschützt/)).toBeNull();
  });
});

describe("responsive layout", () => {
  const setWidth = resizeWorkspace;
  afterEach(restoreWorkspaceWidth);

  it("keeps every panel at 1280 pixels with the canvas above its minimum", () => {
    expect(fitLayout(DEFAULT_LAYOUT, 1280 - NAV_PX)).toBe(DEFAULT_LAYOUT);
    expect(
      (canvasShare(DEFAULT_LAYOUT) * (1280 - NAV_PX)) / 100,
    ).toBeGreaterThanOrEqual(MIN_CANVAS_PX);
  });

  it("collapses the inspector first, then the agent explorer", () => {
    expect(fitLayout(DEFAULT_LAYOUT, 800)).toMatchObject({
      inspectorOpen: false,
      agentOpen: true,
    });
    expect(fitLayout(DEFAULT_LAYOUT, 500)).toMatchObject({
      inspectorOpen: false,
      agentOpen: false,
    });
    const wide = { ...DEFAULT_LAYOUT, agentWidth: 30, inspectorWidth: 30 };
    expect(fitLayout(wide, 1280 - NAV_PX).inspectorOpen).toBe(false);
  });

  it("collapses panels when the window shrinks and lets the user reopen them", () => {
    setWidth(1280);
    renderWorkspace();
    expect(zone("Detail Inspector")).not.toBeNull();
    setWidth(900);
    expect(zone("Detail Inspector")).toBeNull();
    expect(zone("Agent Explorer")).not.toBeNull();
    setWidth(600);
    expect(zone("Agent Explorer")).toBeNull();
    expect(zone("Research Canvas")).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Detail Inspector" }));
    expect(zone("Detail Inspector")).not.toBeNull();
  });
});
