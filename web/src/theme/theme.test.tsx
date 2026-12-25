import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ThemeSelect } from "../components/ThemeSelect";
import {
  applyPreference,
  installTokens,
  loadPreference,
  savePreference,
} from "./theme";

afterEach(() => {
  cleanup();
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
});

function failingStorage(): Storage {
  const fail = () => {
    throw new Error("blocked");
  };
  return {
    length: 0,
    clear: fail,
    getItem: fail,
    key: fail,
    removeItem: fail,
    setItem: fail,
  };
}

describe("theme preference", () => {
  it("defaults to the system setting", () => {
    expect(loadPreference()).toBe("system");
  });

  it("remembers an explicit choice and forgets it for system", () => {
    savePreference("dark");
    expect(loadPreference()).toBe("dark");
    savePreference("system");
    expect(loadPreference()).toBe("system");
  });

  it("falls back to system when storage is blocked", () => {
    expect(loadPreference(failingStorage())).toBe("system");
    expect(() => savePreference("dark", failingStorage())).not.toThrow();
  });

  it("ignores unknown stored values", () => {
    localStorage.setItem("mathlab.theme", "sepia");
    expect(loadPreference()).toBe("system");
  });

  it("sets data-theme only for an explicit mode", () => {
    const root = document.documentElement;
    applyPreference("light", root);
    expect(root.getAttribute("data-theme")).toBe("light");
    applyPreference("system", root);
    expect(root.hasAttribute("data-theme")).toBe(false);
  });

  it("installs the token stylesheet once", () => {
    const first = installTokens(document);
    expect(installTokens(document)).toBe(first);
    expect(document.querySelectorAll("#mathlab-tokens")).toHaveLength(1);
    expect(first.textContent).toContain("--color-primary:");
  });
});

describe("ThemeSelect", () => {
  it("switches the mode and keeps the choice", () => {
    render(<ThemeSelect />);
    fireEvent.change(screen.getByLabelText("Darstellung"), {
      target: { value: "dark" },
    });
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(loadPreference()).toBe("dark");
  });
});
