/**
 * Panel sizes of the run workspace (UI §3.1; F-15.03). Widths are percent of the workspace width,
 * the timeline height is percent of its height. The defaults leave the research canvas 55 % of the
 * width; the limits keep it at no less than 40 %. Sizes are kept per browser profile, which stands
 * in for "per user" until the client knows its user; storage errors fall back to the defaults.
 */
export interface Layout {
  agentWidth: number;
  inspectorWidth: number;
  timelineHeight: number;
  agentOpen: boolean;
  inspectorOpen: boolean;
  timelineOpen: boolean;
}

export const DEFAULT_LAYOUT: Layout = {
  agentWidth: 20,
  inspectorWidth: 25,
  timelineHeight: 32,
  agentOpen: true,
  inspectorOpen: true,
  timelineOpen: true,
};

export const LIMITS = {
  side: { min: 12, max: 30 },
  timeline: { min: 10, max: 60 },
} as const;

const STORAGE_KEY = "mathlab.layout";

export function clamp(
  value: number,
  { min, max }: { min: number; max: number },
): number {
  return Math.min(max, Math.max(min, value));
}

/** Share of the width left to the research canvas, in percent. */
export function canvasShare(layout: Layout): number {
  return (
    100 -
    (layout.agentOpen ? layout.agentWidth : 0) -
    (layout.inspectorOpen ? layout.inspectorWidth : 0)
  );
}

function number(
  value: unknown,
  fallback: number,
  limits: { min: number; max: number },
) {
  return typeof value === "number" && Number.isFinite(value)
    ? clamp(value, limits)
    : fallback;
}

function flag(value: unknown, fallback: boolean): boolean {
  return typeof value === "boolean" ? value : fallback;
}

/** Read the stored layout; unknown, broken or out-of-range values become defaults or limits. */
export function loadLayout(
  storage: Storage | undefined = globalThis.localStorage,
): Layout {
  let raw: unknown;
  try {
    raw = JSON.parse(storage?.getItem(STORAGE_KEY) ?? "null");
  } catch {
    return DEFAULT_LAYOUT;
  }
  if (typeof raw !== "object" || raw === null) return DEFAULT_LAYOUT;
  const r = raw as Record<string, unknown>;
  const d = DEFAULT_LAYOUT;
  return {
    agentWidth: number(r.agentWidth, d.agentWidth, LIMITS.side),
    inspectorWidth: number(r.inspectorWidth, d.inspectorWidth, LIMITS.side),
    timelineHeight: number(r.timelineHeight, d.timelineHeight, LIMITS.timeline),
    agentOpen: flag(r.agentOpen, d.agentOpen),
    inspectorOpen: flag(r.inspectorOpen, d.inspectorOpen),
    timelineOpen: flag(r.timelineOpen, d.timelineOpen),
  };
}

export function saveLayout(
  layout: Layout,
  storage: Storage | undefined = globalThis.localStorage,
): void {
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify(layout));
  } catch {
    // Not remembered; the layout still applies for this page.
  }
}

/** CSS grid templates for the workspace; collapsed panels and their handles take no space. */
export function gridTemplate(layout: Layout): {
  columns: string;
  rows: string;
} {
  const side = (open: boolean, width: number) => (open ? `${width}%` : "0");
  const handle = (open: boolean) => (open ? "var(--size-handle)" : "0");
  return {
    columns: [
      side(layout.agentOpen, layout.agentWidth),
      handle(layout.agentOpen),
      "1fr",
      handle(layout.inspectorOpen),
      side(layout.inspectorOpen, layout.inspectorWidth),
    ].join(" "),
    rows: [
      "auto",
      "1fr",
      handle(layout.timelineOpen),
      layout.timelineOpen ? `${layout.timelineHeight}%` : "0",
    ].join(" "),
  };
}

/** Narrowest research canvas in pixels before side panels collapse on their own (F-15.07). */
export const MIN_CANVAS_PX = 480;

/** Width of the global navigation in pixels (token `--size-nav`, 14rem at 16 px). */
export const NAV_PX = 224;

/**
 * Collapse side panels until the canvas gets at least `MIN_CANVAS_PX` of `workspacePx`. The
 * inspector goes first, then the agent explorer. At 1280 px the defaults keep every panel.
 */
export function fitLayout(layout: Layout, workspacePx: number): Layout {
  const fits = (l: Layout) =>
    (canvasShare(l) * workspacePx) / 100 >= MIN_CANVAS_PX;
  let fitted = layout;
  if (!fits(fitted) && fitted.inspectorOpen)
    fitted = { ...fitted, inspectorOpen: false };
  if (!fits(fitted) && fitted.agentOpen)
    fitted = { ...fitted, agentOpen: false };
  return fitted;
}

/** Side panels collapsed for lack of width. This is not a choice of the user and never stored. */
export interface AutoCollapsed {
  readonly agentOpen: boolean;
  readonly inspectorOpen: boolean;
  readonly timelineOpen: boolean;
}

export const NONE_COLLAPSED: AutoCollapsed = {
  agentOpen: false,
  inspectorOpen: false,
  timelineOpen: false,
};

/**
 * Panels to collapse after the workspace got `workspacePx` wide. A narrower window collapses
 * whatever no longer fits. A wider one only gives panels back, so a panel the user reopened in a
 * narrow window stays open until the window shrinks again. A panel comes back only if it fits next
 * to those on screen, the agent explorer first.
 */
export function autoCollapse(
  layout: Layout,
  current: AutoCollapsed,
  workspacePx: number,
  shrunk: boolean,
): AutoCollapsed {
  if (shrunk) {
    const fitted = fitLayout(layout, workspacePx);
    return {
      agentOpen: layout.agentOpen && !fitted.agentOpen,
      inspectorOpen: layout.inspectorOpen && !fitted.inspectorOpen,
      timelineOpen: false,
    };
  }
  let next = current;
  for (const key of ["agentOpen", "inspectorOpen"] as const) {
    if (!next[key]) continue;
    const restored = { ...next, [key]: false };
    const share = canvasShare(shownLayout(layout, restored));
    if ((share * workspacePx) / 100 < MIN_CANVAS_PX) break;
    next = restored;
  }
  return next;
}

/** The layout on screen: the user's choice minus what is collapsed for lack of width. */
export function shownLayout(layout: Layout, collapsed: AutoCollapsed): Layout {
  return {
    ...layout,
    agentOpen: layout.agentOpen && !collapsed.agentOpen,
    inspectorOpen: layout.inspectorOpen && !collapsed.inspectorOpen,
  };
}
