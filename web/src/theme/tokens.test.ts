import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { readStylesheet } from "../styles/readStylesheet";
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

    it.each(ROLES)("status role %s as text on its tinted area", (role) => {
      const tint = palette.tints[role];
      expect(contrastRatio(palette.roles[role], tint)).toBeGreaterThanOrEqual(
        AA_TEXT,
      );
      expect(tint).not.toBe(palette.surface);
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
      ...ROLES.map((r) => `--color-${r}-tint`),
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
    expect(files.some((f) => f.endsWith("base.css"))).toBe(true);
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
  const css = readStylesheet();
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
    const css = readStylesheet();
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
    const css = readStylesheet();
    expect(css).toMatch(
      /\.timeline-row-node\[data-selected\]\s*\{[^}]*box-shadow:\s*inset 3px 0 0 var\(--color-primary\)/,
    );
    expect(css).not.toMatch(/\.timeline-row-node:hover\s*\{[^}]*box-shadow/);
  });
});

describe("controls and dividers (F-15.31)", () => {
  const css = readStylesheet();
  const rules = [
    ...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g),
  ].map((m) => ({
    selector: (m[1] ?? "").replace(/\s+/g, " ").trim(),
    body: m[2] ?? "",
  }));
  const body = (part: RegExp) =>
    rules.find((r) => part.test(r.selector))?.body ?? "";

  it("styles buttons, inputs and selects from the tokens", () => {
    const base = body(/^:where\( button, input:not.*select, textarea \)$/);
    expect(base).toContain("background: var(--color-background)");
    expect(base).toContain("solid var(--color-border);");
    expect(base).toContain("border-radius: var(--radius-sm)");
  });

  it("shows the keyboard focus on every control", () => {
    const focus = body(/button, input, select, textarea.*:focus-visible$/);
    expect(focus).toContain("outline: 2px solid var(--color-primary)");
    // Only the drag handle and the chart marks drop the outline; both mark focus themselves.
    expect(
      rules
        .filter((r) => /outline:\s*(none|0)/.test(r.body))
        .map((r) => r.selector),
    ).toEqual([
      ".resize-handle:hover, .resize-handle:focus-visible",
      ".viz-series [tabindex]:focus, .viz-series [tabindex]:hover",
    ]);
  });

  it("keeps the strong border colour for controls only", () => {
    const strong = rules
      .filter((r) => /border[\w-]*:[^;]*var\(--color-border\)/.test(r.body))
      .map((r) => r.selector)
      .filter(
        (s) =>
          !/button|input|select|textarea|toggle|nav-entry|palette|--xy|run-id-copy|knowledge-canvas/.test(
            s,
          ),
      );
    expect(strong).toEqual([]);
  });

  it("keeps the strong border on controls and graph nodes", () => {
    for (const selector of [
      /\.run-id-copy$/,
      /button, input:not.*textarea \)$/,
    ]) {
      expect(body(selector)).not.toContain("--color-border-subtle");
    }
    expect(css).toMatch(/--xy-node-border: 1px solid var\(--color-border\);/);
  });

  it("does not highlight a disabled button on hover", () => {
    expect(css).toContain(":where(button:hover:not(:disabled))");
  });

  it("draws the focus ring of list rows inside the scroll box", () => {
    expect(body(/\.timeline-row-node:focus-visible$/)).toContain(
      "outline-offset: -2px",
    );
  });

  it("lays the form grid out in one column with the label above", () => {
    expect(body(/\.form-grid$/)).toContain("gap: var(--space-3)");
    const label = body(/\.form-grid label$/);
    expect(label).toContain("display: grid");
    expect(label).toContain("gap: var(--space-1)");
  });
});

describe("status areas and numbers (F-15.20)", () => {
  const css = readStylesheet();

  it.each(ROLES)("tints the badge of role %s with its own colour", (role) => {
    expect(css).toMatch(
      new RegExp(
        `\\.status-badge\\[data-role="${role}"\\]\\s*\\{[^}]*` +
          `background: var\\(--color-${role}-tint\\)`,
      ),
    );
  });

  it("sets digits to equal widths everywhere", () => {
    expect(css).toMatch(/body\s*\{[^}]*font-variant-numeric: tabular-nums;/);
  });

  it("has the steps xs and 2xl and scales the large ones", () => {
    expect(Object.keys(FONT_SIZES)).toContain("xs");
    for (const size of [FONT_SIZES.xl, FONT_SIZES["2xl"]])
      expect(size).toMatch(/^clamp\(/);
  });
});
