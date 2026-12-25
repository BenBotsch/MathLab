import { highlightLean } from "../../verification";

/** Read-only Lean code with line anchors; lines with a diagnostic are marked. */
export function LeanCode({
  source,
  marked,
}: {
  source: string;
  marked: Set<number>;
}) {
  return (
    <pre className="lean-code" aria-label="Lean-Code">
      {source.split("\n").map((line, i) => (
        <span
          key={i}
          id={`lean-line-${i + 1}`}
          className="lean-line"
          data-marked={marked.has(i + 1) || undefined}
        >
          <span className="lean-lineno">{i + 1}</span>
          {highlightLean(line).map((t, j) => (
            <span key={j} className={`lean-${t.kind}`}>
              {t.text}
            </span>
          ))}
          {"\n"}
        </span>
      ))}
    </pre>
  );
}
