import type { leanMessages, parseLog } from "../../verification";

/** Tool log of a check with its diagnostics, linked to the code lines (F-17.04). */
export function ToolLog({
  log,
  messages,
}: {
  log: ReturnType<typeof parseLog>;
  messages: ReturnType<typeof leanMessages>;
}) {
  return (
    <>
      <h5>Toollog</h5>
      <p>
        Exit-Code {log.exitCode ?? "nicht erfasst"}
        {log.timedOut && ", Zeitlimit überschritten"}
      </p>
      {messages.length > 0 && (
        <ul className="lean-messages" aria-label="Meldungen">
          {messages.map((m, i) => (
            <li key={i} data-severity={m.severity}>
              <a
                href={`#lean-line-${m.line}`}
                onClick={(e) => {
                  // The fragment addresses the view (F-15.26), so it stays as it is.
                  e.preventDefault();
                  document
                    .getElementById(`lean-line-${m.line}`)
                    ?.scrollIntoView?.({ block: "nearest" });
                }}
              >
                Zeile {m.line}:{m.column}
              </a>{" "}
              {m.severity}: {m.message}
            </li>
          ))}
        </ul>
      )}
      <pre className="tool-log">{log.output}</pre>
    </>
  );
}
