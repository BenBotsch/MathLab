import { useSyncExternalStore } from "react";
import { BREAKPOINTS, SIZES } from "./theme/tokens";

/** Width classes of the shell, widest first (F-15.17). */
export type Viewport = "full" | "rail" | "compact" | "phone";

export function viewportFor(width: number): Viewport {
  if (width >= BREAKPOINTS.full) return "full";
  if (width >= BREAKPOINTS.columns) return "rail";
  if (width >= BREAKPOINTS.rail) return "compact";
  return "phone";
}

/** Side panels of a run lie over the canvas instead of beside it. */
export function usesOverlays(viewport: Viewport): boolean {
  return viewport === "compact" || viewport === "phone";
}

const px = (rem: string) => parseFloat(rem) * 16;

/** Width the global navigation takes from the workspace, in pixels. */
export function navWidth(viewport: Viewport): number {
  if (viewport === "full") return px(SIZES.nav);
  return viewport === "phone" ? 0 : px(SIZES.rail);
}

function subscribe(changed: () => void) {
  globalThis.addEventListener("resize", changed);
  return () => globalThis.removeEventListener("resize", changed);
}

export function useViewport(): Viewport {
  return useSyncExternalStore(subscribe, () => viewportFor(window.innerWidth));
}
