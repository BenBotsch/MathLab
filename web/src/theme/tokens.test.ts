import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { AA_GRAPHIC, AA_TEXT, contrastRatio } from "./contrast";
import {
  FONT_SIZES,
  FONTS,
  PALETTES,
  RADII,
  ROLES,
  SIZES,
  SPACE,
  tokensToCss,
} from "./tokens";

describe("contrast", () => {
  it("matches the WCAG reference values", () => {
    expect(contrastRatio("#000000", "#ffffff")).toBeCloseTo(21, 5);
    expect(contrastRatio("#ffffff", "#ffffff")).toBeCloseTo(1, 5);
    // #767676 on white is the usual example right above 4.5:1.
    expect(contrastRatio("#767676", "#ffffff")).toBeGreaterThan(4.5);
    expect(contrastRatio("#777777", "#ffffff")).toBeLessThan(4.5);
  });

  it("rejects colours that are not #rrggbb", () => {
    expect(() => contrastRatio("blue", "#ffffff")).toThrow();
  });
});

describe.each(Object.entries(PALETTES))(
  "%s mode meets WCAG AA",
  (_mode, palette) => {
    const backgrounds = {
      background: palette.background,
      surface: palette.surface,
      "surface-raised": palette["surface-raised"],
      "surface-sunken": palette["surface-sunken"],
    };

    it.each(Object.entries(backgrounds))("text on %s", (_name, bg) => {
      expect(contrastRatio(palette.text, bg)).toBeGreaterThanOrEqual(AA_TEXT);
      expect(contrastRatio(palette["text-muted"], bg)).toBeGreaterThanOrEqual(
        AA_TEXT,
      );
    });

    it.each(ROLES)("status role %s as text on both backgrounds", (role) => {
      for (const bg of Object.values(backgrounds)) {
        expect(contrastRatio(palette.roles[role], bg)).toBeGreaterThanOrEqual(
          AA_TEXT,
        );
      }
    });

    it("borders of controls are visible graphics", () => {
      for (const bg of Object.values(backgrounds)) {
        expect(contrastRatio(palette.border, bg)).toBeGreaterThanOrEqual(
          AA_GRAPHIC,
        );
      }
    });
  },
);

describe("surface levels", () => {
  it.each(Object.entries(PALETTES))("%s mode orders the surfaces", (_m, p) => {
    const lum = (hex: string) => contrastRatio(hex, "#000000");
    expect(lum(p["surface-sunken"])).not.toBe(lum(p.surface));
    expect(p["surface-raised"]).not.toBe(p.surface);
    expect(p["border-subtle"]).not.toBe(p.border);
  });
});

describe("tokensToCss", () => {
  const css = tokensToCss();

  it("defines every token as a custom property", () => {
    const names = [
      ...Object.keys(FONTS).map((k) => `--font-${k}`),
      ...Object.keys(FONT_SIZES).map((k) => `--font-size-${k}`),
      ...Object.keys(SPACE).map((k) => `--space-${k}`),
      ...Object.keys(SIZES).map((k) => `--size-${k}`),
      ...Object.keys(RADII).map((k) => `--radius-${k}`),
      "--color-surface-raised",
      "--color-surface-sunken",
      "--color-border-subtle",
      "--shadow-1",
      "--shadow-2",
      ...ROLES.map((r) => `--color-${r}`),
    ];
    for (const name of names) expect(css).toContain(`${name}:`);
  });

  it("has a dark block for the system setting and for an explicit choice", () => {
    expect(css).toContain("@media (prefers-color-scheme: dark)");
    expect(css).toContain(':root:not([data-theme="light"])');
    expect(css).toContain(':root[data-theme="dark"]');
    expect(css).toContain(PALETTES.dark.background);
  });
});

/** All CSS and TSX sources outside the token module. */
function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.(css|tsx)$/.test(name) ? [path] : [];
  });
}

const TYPO_OR_SPACE =
  /(font-family|font-size|font|padding[\w-]*|margin[\w-]*|gap|row-gap|column-gap)\s*:\s*([^;}]+)/g;
const ALLOWED = /^((var\(--[\w-]+\)|0)(\s+(var\(--[\w-]+\)|0))*|inherit|auto)$/;

describe("fonts, font sizes and spacing come only from tokens", () => {
  const files = sources(join(__dirname, ".."));

  it("scans the stylesheets and components", () => {
    expect(files.some((f) => f.endsWith("styles.css"))).toBe(true);
  });

  it.each(files)("%s", (file) => {
    const text = readFileSync(file, "utf-8");
    const offending = [...text.matchAll(TYPO_OR_SPACE)]
      .map((m) => `${m[1]}: ${(m[2] ?? "").trim()}`)
      .filter((decl) => !ALLOWED.test(decl.split(": ")[1] ?? ""));
    expect(offending).toEqual([]);
    // No inline style objects that could bypass the tokens.
    expect(text).not.toMatch(/style=\{\{/);
  });
});

describe("radius and shadow come only from tokens", () => {
  const css = readFileSync(join(__dirname, "..", "styles.css"), "utf-8");
  it("uses no literal border radius", () => {
    const literal = [...css.matchAll(/border-radius\s*:\s*([^;}]+)/g)]
      .map((m) => (m[1] ?? "").trim())
      .filter((v) => !/^(var\(--[\w-]+\)|0|50%|inherit)$/.test(v));
    expect(literal).toEqual([]);
  });
  it("uses no literal box shadow colour", () => {
    const literal = [...css.matchAll(/box-shadow\s*:\s*([^;}]+)/g)]
      .map((m) => (m[1] ?? "").trim())
      .filter((v) => /#[0-9a-f]{3,8}|rgba?\(/i.test(v));
    expect(literal).toEqual([]);
  });
});

describe("colour tokens used in the stylesheet", () => {
  it("are all defined", () => {
    const css = readFileSync(join(__dirname, "..", "styles.css"), "utf-8");
    // `--workspace-*` are set at runtime by the workspace component.
    const defined = new Set(
      [
        ...(
          tokensToCss() +
          css +
          "--workspace-columns: ; --workspace-rows: ;"
        ).matchAll(/(--[\w-]+)\s*:/g),
      ].map((m) => m[1]),
    );
    const used = [...css.matchAll(/var\((--[\w-]+)/g)].map((m) => m[1]);
    expect(used.length).toBeGreaterThan(0);
    expect(used.filter((name) => !defined.has(name))).toEqual([]);
  });

  it("marks the selected timeline row with an edge that hover does not have", () => {
    const css = readFileSync(join(__dirname, "..", "styles.css"), "utf-8");
    expect(css).toMatch(
      /\.timeline-row-node\[data-selected\]\s*\{[^}]*box-shadow:\s*inset 3px 0 0 var\(--color-primary\)/,
    );
    expect(css).not.toMatch(/\.timeline-row-node:hover\s*\{[^}]*box-shadow/);
  });
});
