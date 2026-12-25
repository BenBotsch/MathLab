import katex from "katex";
import "katex/dist/katex.min.css";
import { useMemo } from "react";

/**
 * LaTeX through KaTeX. Invalid LaTeX is shown as an error inside the formula instead of breaking
 * the view; KaTeX escapes the input, so no markup of the event reaches the page.
 */
export function Latex({ source, testId }: { source: string; testId?: string }) {
  const html = useMemo(
    () =>
      katex.renderToString(source, {
        displayMode: true,
        throwOnError: false,
        trust: false,
      }),
    [source],
  );
  return (
    <div
      className="latex"
      data-testid={testId}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
