import katex from "katex";
import "katex/dist/katex.min.css";
import { useMemo } from "react";

/** The formula itself; `Latex` loads this module, and KaTeX with it, for the first formula. */
export function KatexFormula({
  source,
  inline,
}: {
  source: string;
  inline: boolean;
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
  return <span dangerouslySetInnerHTML={{ __html: html }} />;
}
