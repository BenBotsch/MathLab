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
  timelineHeight: 25,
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
 * inspector goes first, then the agent explorer; nothing is reopened, so a panel the user opens
 * again stays open until the window shrinks once more. At 1280 px the defaults keep every panel.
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
