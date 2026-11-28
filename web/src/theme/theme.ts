/**
 * Light and dark mode (UI §14.1; F-15.06). `system` follows `prefers-color-scheme`; an explicit
 * choice sets `data-theme` on `<html>`. The choice is a per-browser convenience, so storage
 * errors (private mode, blocked storage) fall back to `system` instead of failing.
 */
import { tokensToCss } from "./tokens";

export type ThemePreference = "system" | "light" | "dark";

const STORAGE_KEY = "mathlab.theme";

export function loadPreference(
  storage: Storage | undefined = globalThis.localStorage,
): ThemePreference {
  try {
    const value = storage?.getItem(STORAGE_KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

export function savePreference(
  preference: ThemePreference,
  storage: Storage | undefined = globalThis.localStorage,
): void {
  try {
    if (preference === "system") storage?.removeItem(STORAGE_KEY);
    else storage?.setItem(STORAGE_KEY, preference);
  } catch {
    // Not remembered; the mode still applies for this page.
  }
}

export function applyPreference(
  preference: ThemePreference,
  root: HTMLElement,
): void {
  if (preference === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", preference);
}

/** Inject the token stylesheet once; returns the `<style>` element. */
export function installTokens(doc: Document): HTMLStyleElement {
  const existing = doc.getElementById("mathlab-tokens");
  if (existing instanceof HTMLStyleElement) return existing;
  const style = doc.createElement("style");
  style.id = "mathlab-tokens";
  style.textContent = tokensToCss();
  doc.head.prepend(style);
  return style;
}
