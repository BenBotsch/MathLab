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
  /** Cards, popovers, menus and dialogs, lifted above the surface by a shadow. */
  "surface-raised": string;
  /** Wells and inset areas below the surface. */
  "surface-sunken": string;
  border: string;
  /** Dividers inside a panel; decorative, so not held to the 3:1 of `border`. */
  "border-subtle": string;
  /** Colour of the shadow stages (`--shadow-1`, `--shadow-2`). */
  shadow: string;
  text: string;
  "text-muted": string;
  /** Foreground of each role: text, icon and border of status elements. */
  roles: Record<Role, string>;
  /** Tinted background of a status badge of each role (F-15.20). */
  tints: Record<Role, string>;
}

export const PALETTES: Record<"light" | "dark", Palette> = {
  light: {
    background: "#ffffff",
    surface: "#f5f7fa",
    "surface-raised": "#ffffff",
    "surface-sunken": "#f0f3f6",
    border: "#7d8590",
    "border-subtle": "#d0d7de",
    shadow: "rgb(27 31 36 / 0.16)",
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
    tints: {
      primary: "#dde8f4",
      success: "#eff6f1",
      warning: "#efe8db",
      danger: "#fbebec",
      "danger-strong": "#eedce0",
      discovery: "#f6f3fd",
      neutral: "#e7e9ea",
    },
  },
  dark: {
    background: "#0d1117",
    surface: "#161b22",
    "surface-raised": "#1c2128",
    "surface-sunken": "#010409",
    border: "#6e7681",
    "border-subtle": "#30363d",
    shadow: "rgb(1 4 9 / 0.6)",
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
    tints: {
      primary: "#1f2e41",
      success: "#1c3128",
      warning: "#302d22",
      danger: "#37282d",
      "danger-strong": "#302329",
      discovery: "#2d2b41",
      neutral: "#252b32",
    },
  },
};

/** Typography: one sans-serif family for the interface, one monospace for ids and Lean. */
export const FONTS = {
  sans: 'system-ui, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
  mono: 'ui-monospace, "Cascadia Mono", "Segoe UI Mono", Consolas, monospace',
} as const;

/** The large steps grow with the window between a smallest and a largest size (F-15.20). */
export const FONT_SIZES = {
  xs: "0.75rem",
  sm: "0.8125rem",
  md: "0.9375rem",
  lg: "1.125rem",
  xl: "clamp(1.25rem, 1.1rem + 0.5vw, 1.375rem)",
  "2xl": "clamp(1.5rem, 1.2rem + 1vw, 1.875rem)",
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
  /** Navigation reduced to icons, and the drawer's trigger on narrow windows (F-15.17). */
  rail: "3.5rem",
  /** Smallest hit area of a control that is drawn thinner than that (F-15.17). */
  touch: "2.75rem",
  handle: "0.375rem",
  icon: "1rem",
  border: "1px",
  radius: "0.25rem",
} as const;

/**
 * Window widths in pixels from which the shell changes (F-15.17): below `full` the navigation is
 * an icon rail, below `columns` the side panels of a run are overlays, below `rail` the
 * navigation is a drawer. Media queries cannot read custom properties, so `viewport.ts` applies
 * them.
 */
export const BREAKPOINTS = {
  full: 1280,
  columns: 1024,
  rail: 768,
} as const;

/** Radius scale: controls, cards and overlays (dialogs, menus). `SIZES.radius` equals `sm`. */
export const RADII = {
  sm: "0.25rem",
  md: "0.375rem",
  lg: "0.5rem",
} as const;

function paletteVars(palette: Palette): string {
  const lines = [
    `--color-background: ${palette.background};`,
    `--color-surface: ${palette.surface};`,
    `--color-surface-raised: ${palette["surface-raised"]};`,
    `--color-surface-sunken: ${palette["surface-sunken"]};`,
    `--color-border: ${palette.border};`,
    `--color-border-subtle: ${palette["border-subtle"]};`,
    `--color-shadow: ${palette.shadow};`,
    `--shadow-1: 0 1px 2px ${palette.shadow};`,
    `--shadow-2: 0 4px 12px ${palette.shadow};`,
    `--color-text: ${palette.text};`,
    `--color-text-muted: ${palette["text-muted"]};`,
    ...ROLES.map((role) => `--color-${role}: ${palette.roles[role]};`),
    ...ROLES.map((role) => `--color-${role}-tint: ${palette.tints[role]};`),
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
    ...scaleVars("radius", RADII),
  ].join("\n");
  const light = paletteVars(PALETTES.light);
  const dark = paletteVars(PALETTES.dark);
  return [
    `:root {\n${fixed}\n${light}\n  color-scheme: light;\n}`,
    `@media (prefers-color-scheme: dark) {\n  :root:not([data-theme="light"]) {\n${dark}\n  color-scheme: dark;\n  }\n}`,
    `:root[data-theme="dark"] {\n${dark}\n  color-scheme: dark;\n}`,
  ].join("\n");
}
