import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";

const IMPORT = /^@import "(.+)";$/gm;

/**
 * The stylesheet as the browser gets it: `src/styles.css` with every import inlined in order.
 * For tests only; Vitest runs with `web/` as the working directory.
 */
export function readStylesheet(): string {
  const index = resolve(process.cwd(), "src/styles.css");
  return readFileSync(index, "utf-8").replace(IMPORT, (_, path: string) =>
    readFileSync(join(dirname(index), path), "utf-8"),
  );
}

/** File names imported by the index, in cascade order. */
export function importedFiles(): string[] {
  const index = resolve(process.cwd(), "src/styles.css");
  return [...readFileSync(index, "utf-8").matchAll(IMPORT)].map((m) =>
    (m[1] ?? "").replace("./styles/", ""),
  );
}
