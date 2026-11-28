/**
 * Design tokens of the research shell (UI §14.1, §14.2, §4.3; F-15.06).
 *
 * This module is the single source of colours, fonts, font sizes and spacing. `tokensToCss`
 * turns it into CSS custom properties; components and stylesheets use only those `var(--…)`
 * names, so a value never appears twice. The contrast test checks every text and status colour
 * of both modes against WCAG AA.
 */

/** Node status of the proof search graph (UI §4.3), as in `mathlab.core.status.ProofNodeStatus`. */
export const NODE_STATUSES = [
  "VERIFIED",
  "RUNNING",
  "WAITING",
  "FAILED",
  "CONJECTURED",
  "ABANDONED",
  "REFUTED",
] as const;
export type NodeStatus = (typeof NODE_STATUSES)[number];

/** Semantic colour roles of UI §14.2, plus a darker danger shade for `REFUTED` (UI §4.3). */
export const ROLES = [
  "primary",
  "success",
  "warning",
  "danger",
  "danger-strong",
  "discovery",
  "neutral",
] as const;
export type Role = (typeof ROLES)[number];

/** Which role colours a node status; the label and icon carry the meaning on their own. */
export const STATUS_ROLE: Record<NodeStatus, Role> = {
  VERIFIED: "success",
  RUNNING: "primary",
  WAITING: "warning",
  FAILED: "danger",
  CONJECTURED: "discovery",
  ABANDONED: "neutral",
  REFUTED: "danger-strong",
};

export interface Palette {
  /** Window background. */
  background: string;
  /** Panels and badges. */
  surface: string;
  border: string;
  text: string;
  "text-muted": string;
  /** Foreground of each role: text, icon and border of status elements. */
  roles: Record<Role, string>;
}

export const PALETTES: Record<"light" | "dark", Palette> = {
  light: {
    background: "#ffffff",
    surface: "#f5f7fa",
    border: "#7d8590",
    text: "#1b1f24",
    "text-muted": "#4b5563",
    roles: {
      primary: "#0b5cad",
      success: "#1a7f37",
      warning: "#8a5a00",
      danger: "#cf222e",
      "danger-strong": "#82071e",
      discovery: "#8250df",
      neutral: "#57606a",
    },
  },
  dark: {
    background: "#0d1117",
    surface: "#161b22",
    border: "#6e7681",
    text: "#e6edf3",
    "text-muted": "#9da7b3",
    roles: {
      primary: "#58a6ff",
      success: "#3fb950",
      warning: "#d29922",
      danger: "#ff7b72",
      "danger-strong": "#f0605a",
      discovery: "#bc8cff",
      neutral: "#8b949e",
    },
  },
};

/** Typography: one sans-serif family for the interface, one monospace for ids and Lean. */
export const FONTS = {
  sans: 'system-ui, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
  mono: 'ui-monospace, "Cascadia Mono", "Segoe UI Mono", Consolas, monospace',
} as const;

export const FONT_SIZES = {
  sm: "0.8125rem",
  md: "0.9375rem",
  lg: "1.125rem",
  xl: "1.375rem",
} as const;

export const SPACE = {
  "1": "0.25rem",
  "2": "0.5rem",
  "3": "0.75rem",
  "4": "1rem",
  "6": "1.5rem",
} as const;

/** Sizes of the standard layout: a thin header leaves the window to the workspace (UI §14.1). */
export const SIZES = {
  header: "3rem",
  nav: "14rem",
  handle: "0.375rem",
  icon: "1rem",
  border: "1px",
  radius: "0.25rem",
} as const;

function paletteVars(palette: Palette): string {
  const lines = [
    `--color-background: ${palette.background};`,
    `--color-surface: ${palette.surface};`,
    `--color-border: ${palette.border};`,
    `--color-text: ${palette.text};`,
    `--color-text-muted: ${palette["text-muted"]};`,
    ...ROLES.map((role) => `--color-${role}: ${palette.roles[role]};`),
  ];
  return lines.map((line) => `  ${line}`).join("\n");
}

function scaleVars(prefix: string, scale: Record<string, string>): string[] {
  return Object.entries(scale).map(
    ([key, value]) => `  --${prefix}-${key}: ${value};`,
  );
}

/**
 * CSS custom properties for both modes. Light is the default; dark follows the system setting
 * unless the user chose a mode, which `data-theme` on `<html>` records.
 */
export function tokensToCss(): string {
  const fixed = [
    ...scaleVars("font", FONTS),
    ...scaleVars("font-size", FONT_SIZES),
    ...scaleVars("space", SPACE),
    ...scaleVars("size", SIZES),
  ].join("\n");
  const light = paletteVars(PALETTES.light);
  const dark = paletteVars(PALETTES.dark);
  return [
    `:root {\n${fixed}\n${light}\n  color-scheme: light;\n}`,
    `@media (prefers-color-scheme: dark) {\n  :root:not([data-theme="light"]) {\n${dark}\n  color-scheme: dark;\n  }\n}`,
    `:root[data-theme="dark"] {\n${dark}\n  color-scheme: dark;\n}`,
  ].join("\n");
}
