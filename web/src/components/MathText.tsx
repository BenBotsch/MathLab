import type { ReactNode } from "react";
import { Latex } from "./Latex";

// A code fence, a code span, `$$…$$`, `\[…\]`, `\(…\)` or `$…$`. The opening `$` must not be
// followed and the closing one not preceded by a space, so prices stay text.
const PART =
  /(```|~~~)[^\n]*\n([\s\S]*?)\1|`([^`\n]+)`|\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|\$(?!\s)([^$`]+?)(?<![\s\\])\$(?!\d)/g;

/** Text of a model with its formulas set by KaTeX and its code as code; the rest stays literal. */
export function MathText({ text }: { text: string }) {
  const parts: ReactNode[] = [];
  let end = 0;
  for (const match of text.matchAll(PART)) {
    const [all, , fence, code, dollars, bracket, paren, dollar] = match;
    const key = match.index;
    parts.push(text.slice(end, key));
    end = key + all.length;
    const display = dollars ?? bracket;
    if (fence !== undefined)
      parts.push(
        <code key={key} className="math-text-fence">
          {fence}
        </code>,
      );
    else if (code !== undefined) parts.push(<code key={key}>{code}</code>);
    else if (display !== undefined)
      parts.push(<Latex key={key} source={display} />);
    else parts.push(<Latex key={key} source={paren ?? dollar!} inline />);
  }
  parts.push(text.slice(end));
  return <div className="math-text">{parts}</div>;
}
