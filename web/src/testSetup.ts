import { beforeEach } from "vitest";

// jsdom reports a 1024 px window; tests run at the 1280 px desktop width of F-15.07 unless they
// change it, so the responsive layout does not collapse panels the tests expect. Test files in
// the node environment have no window.
if (typeof window !== "undefined") {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: 1280,
  });
}

// The view is addressed by the URL (F-15.26), which jsdom keeps between tests of one file.
if (typeof window !== "undefined") {
  beforeEach(() => window.history.replaceState(null, "", "/"));
}
