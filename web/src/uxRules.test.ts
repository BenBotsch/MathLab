import { describe, expect, it } from "vitest";
import { readStylesheet } from "./styles/readStylesheet";

/**
 * UX rule "kein endlos blinkender Graph" (UI §14.4; F-15.10): the only endless animation is the
 * spinner of a running status, and it stops when the user asks for reduced motion.
 */
const css = readStylesheet().replace(/\/\*[\s\S]*?\*\//g, "");

describe("motion", () => {
  it("animates endlessly only the spinner", () => {
    const endless = [
      ...css.matchAll(/([^{}]+)\{[^}]*animation:[^;}]*infinite/g),
    ].map((m) => m[1]!.trim());
    expect(endless).toEqual([".spin"]);
  });

  it("stops the spinner under prefers-reduced-motion", () => {
    expect(css).toMatch(
      /@media \(prefers-reduced-motion: reduce\)\s*\{\s*\.spin\s*\{\s*animation: none;/,
    );
  });

  it("does not blink", () => {
    expect(css).not.toMatch(/text-decoration:\s*blink|@keyframes\s+blink/);
  });
});
