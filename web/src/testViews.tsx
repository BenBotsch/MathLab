import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { App } from "./App";
import { Latex } from "./components/Latex";

/**
 * Pages, proof graph and KaTeX are loaded on demand (F-26.23). Tests of what a view does load them
 * first, so that they neither wait for a slow first import nor see the loading state. The loading
 * itself is tested in `lazyView.test.tsx`.
 */

// The first import took more than 25 s on a loaded machine; the limits only end a load that hangs.
export const LOAD_MS = 110_000;
export const LOAD_HOOK_MS = 120_000;
const unavailable: typeof fetch = async () =>
  new Response(JSON.stringify({ error: "x", message: "y" }), { status: 404 });

/** Show each address once and wait for its code. */
export async function loadViews(...hashes: string[]) {
  for (const hash of hashes) {
    window.history.replaceState(null, "", hash);
    render(<App fetchFn={unavailable} />);
    await waitFor(
      () => {
        if (screen.queryByText(/^Lade (Ansicht|Beweisgraph) …$/))
          throw new Error(`${hash} still loading`);
      },
      { timeout: LOAD_MS },
    );
    cleanup();
  }
  window.history.replaceState(null, "", "#");
}

export async function loadKatex() {
  const { container } = render(<Latex source="x" />);
  await waitFor(
    () => {
      if (!container.querySelector(".katex")) throw new Error("no KaTeX yet");
    },
    { timeout: LOAD_MS },
  );
  cleanup();
}
