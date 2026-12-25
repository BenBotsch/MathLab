import type { LemmaEntry } from "../../provenance";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/EmptyState";
import { Panel } from "../ui/Panel";
import { LemmaRecheck } from "./LemmaRecheck";

const LEMMA_KIND: Record<LemmaEntry["kind"], string> = {
  LIBRARY: "Bibliothek",
  LEMMA: "Lemma",
  SOURCE: "Quelle",
};

/** Lemmas of the node with source, version and status (UI §7.1 points 5 and 10; F-17.05). */
export function LemmaProvenanceView({
  entries,
  onSeek,
  runId,
  fetchFn = fetch,
}: {
  entries: readonly LemmaEntry[];
  onSeek?: ((sequence: number) => void) | undefined;
  runId?: string | undefined;
  fetchFn?: typeof fetch;
}) {
  return (
    <Panel label="Lemmata und Provenienz" level={4}>
      {entries.length === 0 ? (
        <EmptyState>Keine Lemmata oder Quellen erfasst.</EmptyState>
      ) : (
        <ul className="lemma-list">
          {entries.map((entry, i) => (
            <li key={i} data-status={entry.status}>
              {LEMMA_KIND[entry.kind]} <code>{entry.name}</code>,{" "}
              {entry.source === null ? (
                <strong>ohne Quelle</strong>
              ) : (
                <>
                  Quelle <code>{entry.source}</code>
                </>
              )}
              ,{" "}
              {entry.status === "VERIFIED"
                ? "✓ verifiziert"
                : "nicht verifiziert"}
              {onSeek && (
                <>
                  {" "}
                  <Button onClick={() => onSeek(entry.sequence)}>
                    In Timeline zeigen (#{entry.sequence})
                  </Button>
                </>
              )}
              {runId && entry.lemmaId && entry.status === "VERIFIED" && (
                <LemmaRecheck
                  runId={runId}
                  lemmaId={entry.lemmaId}
                  fetchFn={fetchFn}
                />
              )}
              {entry.results.length > 0 && (
                <ol className="lemma-results" aria-label="Prüfergebnisse">
                  {entry.results.map((r) => (
                    <li key={r.resultId}>
                      ✓ Prüfergebnis <code>{r.resultId}</code> (#{r.sequence})
                    </li>
                  ))}
                </ol>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
