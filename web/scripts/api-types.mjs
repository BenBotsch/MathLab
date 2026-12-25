// Generates src/generated/api-schema.ts from docs/reference/openapi-v1.json (F-26.12).
//
//   node scripts/api-types.mjs          writes the file
//   node scripts/api-types.mjs --check  fails if the committed file differs from the schema
//
// The schema is itself checked against the backend by `mathlab.api.openapi --check`, so the chain
// backend, schema, client types has no manual step.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import openapiTS, { astToString } from "openapi-typescript";

const schema = new URL("../../docs/reference/openapi-v1.json", import.meta.url);
const target = new URL("../src/generated/api-schema.ts", import.meta.url);

const HEADER = `/**
 * Types of the MathLab API, generated from docs/reference/openapi-v1.json by
 * scripts/api-types.mjs (\`pnpm api:generate\`). Do not edit by hand.
 */

`;

const generated = HEADER + astToString(await openapiTS(schema));

if (process.argv.includes("--check")) {
  let current = "";
  try {
    current = readFileSync(target, "utf8");
  } catch {
    // A missing file counts as out of date.
  }
  if (current !== generated) {
    console.error(
      `${fileURLToPath(target)} is out of date with docs/reference/openapi-v1.json; run \`pnpm api:generate\`.`,
    );
    process.exit(1);
  }
  console.log("api types match docs/reference/openapi-v1.json");
} else {
  writeFileSync(target, generated);
  console.log(`wrote ${fileURLToPath(target)}`);
}
