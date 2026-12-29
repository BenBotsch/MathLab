import { useSyncExternalStore } from "react";

export type ActiveTheme = "light" | "dark";

/** The system setting; `null` where the browser cannot tell, as in jsdom. */
const systemDark = (): MediaQueryList | null =>
  typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)")
    : null;

function subscribe(onChange: () => void): () => void {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, {
    attributeFilter: ["data-theme"],
  });
  const query = systemDark();
  query?.addEventListener("change", onChange);
  return () => {
    observer.disconnect();
    query?.removeEventListener("change", onChange);
  };
}

function activeTheme(): ActiveTheme {
  const chosen = document.documentElement.getAttribute("data-theme");
  if (chosen === "light" || chosen === "dark") return chosen;
  return systemDark()?.matches ? "dark" : "light";
}

/**
 * The theme on screen, by the same rule as the token stylesheet: the choice in `data-theme`,
 * else the system setting. Only for content that CSS cannot recolour, such as a stored image.
 */
export function useActiveTheme(): ActiveTheme {
  return useSyncExternalStore(subscribe, activeTheme);
}
