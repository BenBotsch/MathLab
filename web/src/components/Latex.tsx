import { lazy, Suspense } from "react";

interface Formula {
  source: string;
  inline: boolean;
}

/** The LaTeX source, shown until KaTeX is there and in place of it if it cannot be loaded. */
function Source({ source }: Formula) {
  return <code>{source}</code>;
}

// A formula stays readable without KaTeX, so a failed download does not fail the view around it.
const KatexFormula = lazy(() =>
  import("./KatexFormula").then(
    (module) => ({ default: module.KatexFormula }),
    () => ({ default: Source }),
  ),
);

/**
 * LaTeX through KaTeX. Invalid LaTeX is shown as an error inside the formula instead of breaking
 * the view; KaTeX escapes the input, so no markup of the event reaches the page.
 */
export function Latex({
  source,
  testId,
  inline = false,
}: {
  source: string;
  testId?: string;
  /** Inside a line of text instead of on a line of its own. */
  inline?: boolean;
}) {
  const Box = inline ? "span" : "div";
  return (
    <Box className="latex" data-testid={testId}>
      <Suspense fallback={<Source source={source} inline={inline} />}>
        <KatexFormula source={source} inline={inline} />
      </Suspense>
    </Box>
  );
}
