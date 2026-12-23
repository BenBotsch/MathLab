import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  type RefObject,
} from "react";
import {
  autoCollapse,
  clamp,
  gridTemplate,
  LIMITS,
  loadLayout,
  NONE_COLLAPSED,
  saveLayout,
  shownLayout,
  type Layout,
} from "../layout";
import { navWidth, usesOverlays, useViewport, viewportFor } from "../viewport";
import { Button } from "./ui/Button";

type SizeKey = "agentWidth" | "inspectorWidth" | "timelineHeight";
type OpenKey = "agentOpen" | "inspectorOpen" | "timelineOpen";
type OverlayKey = Exclude<OpenKey, "timelineOpen">;

/** Keyboard step of a resize handle, in percent. */
const STEP = 2;

/**
 * Run workspace with the zones of UI §3.1 (F-15.03): agent explorer left, research canvas in the
 * middle, detail inspector right, timeline and console at the bottom. The global navigation is
 * the shell's fifth zone. Side panels collapse and resize, the timeline collapses and changes its
 * height. What the user changes is kept through `saveLayout`; panels collapsed for lack of width
 * are not (F-15.25).
 *
 * Below the column breakpoint the side panels open one at a time over the canvas, and on a phone
 * the timeline starts collapsed (F-15.17). Neither changes the stored layout.
 */
export function Workspace({
  agents,
  canvas,
  inspector,
  timeline,
  controls = null,
  replayAt = null,
}: {
  /** Extra controls at the end of the toolbar, e.g. the detail level (F-15.08). */
  controls?: ReactNode;
  agents: ReactNode;
  canvas: ReactNode;
  inspector: ReactNode;
  timeline: ReactNode;
  /** Replay sequence (F-19.07); every zone is then marked as a read-only replay. */
  replayAt?: number | null;
}) {
  const mark =
    replayAt === null ? null : (
      <p className="zone-replay" role="status">
        Replay · Sequenz {replayAt} · schreibgeschützt
      </p>
    );
  const [layout, setLayout] = useState<Layout>(() => loadLayout());
  const [collapsed, setCollapsed] = useState(NONE_COLLAPSED);
  const viewport = useViewport();
  const overlays = usesOverlays(viewport);
  const phone = viewport === "phone";
  const [overlay, setOverlay] = useState<OverlayKey | null>(null);
  const [phoneTimeline, setPhoneTimeline] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  const columnLayout = shownLayout(layout, collapsed);
  const shown = {
    ...columnLayout,
    ...(overlays && {
      agentOpen: overlay === "agentOpen",
      inspectorOpen: overlay === "inspectorOpen",
    }),
    ...(phone && { timelineOpen: phoneTimeline }),
  };
  const ref = useRef<HTMLDivElement>(null);
  const chosen = useRef(layout);
  const lastWidth = useRef(Number.POSITIVE_INFINITY);
  // An overlay takes no track of the grid.
  const { columns, rows } = gridTemplate(
    overlays ? { ...shown, agentOpen: false, inspectorOpen: false } : shown,
  );

  useEffect(() => {
    ref.current?.style.setProperty("--workspace-columns", columns);
    ref.current?.style.setProperty("--workspace-rows", rows);
  }, [columns, rows]);

  useEffect(() => {
    chosen.current = layout;
    saveLayout(layout);
  }, [layout]);

  useEffect(() => {
    // Collapse side panels when the window gets too narrow for the canvas (F-15.07).
    // At the resize event the navigation may still be as wide as before, so the workspace
    // itself is observed as well (F-15.17).
    const fit = () => {
      const current = viewportFor(globalThis.innerWidth);
      if (usesOverlays(current)) {
        // Nothing to collapse; columns that come back are fitted again from scratch.
        lastWidth.current = Number.POSITIVE_INFINITY;
        setCollapsed(NONE_COLLAPSED);
        return;
      }
      setOverlay(null);
      const width =
        ref.current?.clientWidth || globalThis.innerWidth - navWidth(current);
      const shrunk = width < lastWidth.current;
      lastWidth.current = width;
      setCollapsed((current) =>
        autoCollapse(chosen.current, current, width, shrunk),
      );
    };
    fit();
    globalThis.addEventListener("resize", fit);
    // jsdom has no ResizeObserver; its tests change the width with a resize event.
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(fit);
    if (ref.current) observer?.observe(ref.current);
    return () => {
      globalThis.removeEventListener("resize", fit);
      observer?.disconnect();
    };
  }, []);

  useEffect(() => {
    if (!overlays || overlay === null) return;
    ref.current?.querySelector<HTMLElement>("[data-overlay]")?.focus();
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      // A dialog inside the panel closes first.
      const inDialog =
        event.target instanceof Element &&
        event.target.closest('[role="dialog"], [role="alertdialog"]');
      // Under the open navigation drawer the workspace is inert; Escape is the drawer's.
      const covered = ref.current?.closest("[inert]");
      if (event.key !== "Escape" || inDialog || covered) return;
      setOverlay(null);
      opener.current?.focus();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [overlays, overlay]);

  const resize = (key: SizeKey, delta: number) =>
    setLayout((current) => ({
      ...current,
      [key]: clamp(
        current[key] + delta,
        key === "timelineHeight" ? LIMITS.timeline : LIMITS.side,
      ),
    }));

  // The button acts on what is on screen; either way it is now the user's choice.
  const toggle = (key: OpenKey) => {
    if (overlays && key !== "timelineOpen") {
      opener.current = document.activeElement as HTMLElement | null;
      setOverlay(overlay === key ? null : key);
      return;
    }
    if (phone) {
      setPhoneTimeline(!phoneTimeline);
      return;
    }
    setLayout((current) => ({ ...current, [key]: !shown[key] }));
    setCollapsed((current) => ({ ...current, [key]: false }));
  };

  return (
    <div className="run-workspace" ref={ref} data-replay={replayAt !== null}>
      <div className="workspace-toolbar" role="toolbar" aria-label="Panels">
        <PanelToggle
          label="Agent Explorer"
          open={shown.agentOpen}
          onToggle={() => toggle("agentOpen")}
        />
        <PanelToggle
          label="Detail Inspector"
          open={shown.inspectorOpen}
          onToggle={() => toggle("inspectorOpen")}
        />
        <PanelToggle
          label="Timeline & Console"
          open={shown.timelineOpen}
          onToggle={() => toggle("timelineOpen")}
        />
        {controls}
      </div>
      {shown.agentOpen && (
        <>
          <section
            className="zone zone-agents"
            aria-label="Agent Explorer"
            {...(overlays && { "data-overlay": true, tabIndex: -1 })}
          >
            {mark}
            {agents}
          </section>
        </>
      )}
      {shown.agentOpen && !overlays && (
        <>
          <ResizeHandle
            className="handle-agents"
            label="Breite Agent Explorer"
            orientation="vertical"
            value={layout.agentWidth}
            limits={LIMITS.side}
            container={ref}
            onResize={(delta) => resize("agentWidth", delta)}
          />
        </>
      )}
      <section className="zone zone-canvas" aria-label="Research Canvas">
        {mark}
        {canvas}
      </section>
      {shown.inspectorOpen && !overlays && (
        <>
          <ResizeHandle
            className="handle-inspector"
            label="Breite Detail Inspector"
            orientation="vertical"
            value={layout.inspectorWidth}
            limits={LIMITS.side}
            container={ref}
            invert
            onResize={(delta) => resize("inspectorWidth", delta)}
          />
        </>
      )}
      {shown.inspectorOpen && (
        <>
          <section
            className="zone zone-inspector"
            aria-label="Detail Inspector"
            {...(overlays && { "data-overlay": true, tabIndex: -1 })}
          >
            {mark}
            {inspector}
          </section>
        </>
      )}
      {shown.timelineOpen && (
        <>
          <ResizeHandle
            className="handle-timeline"
            label="Höhe Timeline & Console"
            orientation="horizontal"
            value={layout.timelineHeight}
            limits={LIMITS.timeline}
            container={ref}
            invert
            onResize={(delta) => resize("timelineHeight", delta)}
          />
          <section
            className="zone zone-timeline"
            aria-label="Timeline & Console"
          >
            {mark}
            {timeline}
          </section>
        </>
      )}
    </div>
  );
}

function PanelToggle({
  label,
  open,
  onToggle,
}: {
  label: string;
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <Button className="panel-toggle" aria-pressed={open} onClick={onToggle}>
      {label}
    </Button>
  );
}

/**
 * Splitter between two zones (WAI-ARIA separator). Arrow keys move it by `STEP`; dragging moves it
 * by the pointer distance relative to the workspace size. `invert` is for panels that grow
 * towards the start: the inspector grows to the left, the timeline upwards.
 */
function ResizeHandle({
  className,
  label,
  orientation,
  value,
  limits,
  container,
  invert = false,
  onResize,
}: {
  className: string;
  label: string;
  orientation: "vertical" | "horizontal";
  value: number;
  limits: { min: number; max: number };
  container: RefObject<HTMLDivElement | null>;
  invert?: boolean;
  onResize: (delta: number) => void;
}) {
  const sign = invert ? -1 : 1;
  const vertical = orientation === "vertical";

  function onKeyDown(event: KeyboardEvent) {
    const forward = vertical ? "ArrowRight" : "ArrowDown";
    const backward = vertical ? "ArrowLeft" : "ArrowUp";
    if (event.key === forward) onResize(sign * STEP);
    else if (event.key === backward) onResize(-sign * STEP);
    else return;
    event.preventDefault();
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    const rect = container.current?.getBoundingClientRect();
    const size = vertical ? rect?.width : rect?.height;
    if (!size) return;
    let last = vertical ? event.clientX : event.clientY;
    const target = event.currentTarget;
    target.setPointerCapture?.(event.pointerId);
    const move = (e: globalThis.PointerEvent) => {
      const now = vertical ? e.clientX : e.clientY;
      if (!Number.isFinite(now)) return;
      onResize((sign * (now - last) * 100) / size);
      last = now;
    };
    const up = () => {
      target.removeEventListener("pointermove", move);
      target.removeEventListener("pointerup", up);
    };
    target.addEventListener("pointermove", move);
    target.addEventListener("pointerup", up);
  }

  return (
    // A focusable separator is the WAI-ARIA window splitter pattern: arrow keys and the
    // pointer move it, so it does take key and pointer handlers.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <div
      className={`resize-handle ${className}`}
      role="separator"
      tabIndex={0}
      aria-label={label}
      aria-orientation={orientation}
      aria-valuenow={Math.round(value)}
      aria-valuemin={limits.min}
      aria-valuemax={limits.max}
      onKeyDown={onKeyDown}
      onPointerDown={onPointerDown}
    />
  );
}
