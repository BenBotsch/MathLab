import katex from "katex";
import "katex/dist/katex.min.css";
import { useMemo } from "react";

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
  const html = useMemo(
    () =>
      katex.renderToString(source, {
        displayMode: !inline,
        throwOnError: false,
        trust: false,
      }),
    [source, inline],
  );
  const Box = inline ? "span" : "div";
  return (
    <Box
      className="latex"
      data-testid={testId}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
