import { useEffect, useMemo, useState } from "react";
import { getKnowledgeGraph, type KnowledgeGraphResponse } from "../api";
import { listObjects, searchObjects, type ListKind } from "../knowledgeLists";
import { MethodStatistics } from "./MethodStatistics";
import { errorText } from "../errorText";
import { TRUST_LEVEL_LABEL, VERIFICATION_STATUS_LABEL } from "../statusLabels";

type Load =
  | { kind: "loading" }
  | { kind: "loaded"; graph: KnowledgeGraphResponse }
  | { kind: "failed"; message: string };

const TITLE: Readonly<Record<ListKind, string>> = {
  theorems: "Theorems & Lemmas",
  methods: "Methods",
};

/**
 * Searchable list of theorems and lemmas or of proof methods (F-21.11; UI §2.2). Every row shows
 * the verification status, the trust level and the source as the server delivered them. The
 * methods page adds the experience statistics, which do not depend on the graph (F-21.17).
 */
export function KnowledgeLists({
  kind,
  fetchFn,
}: {
  kind: ListKind;
  fetchFn: typeof fetch;
}) {
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [query, setQuery] = useState("");

  useEffect(() => {
    let active = true;
    setLoad({ kind: "loading" });
    getKnowledgeGraph(fetchFn).then(
      (graph) => active && setLoad({ kind: "loaded", graph }),
      (err: unknown) => {
        const message = errorText(err);
        if (active) setLoad({ kind: "failed", message });
      },
    );
    return () => {
      active = false;
    };
  }, [fetchFn]);

  const all = useMemo(
    () => (load.kind === "loaded" ? listObjects(load.graph, kind) : []),
    [load, kind],
  );
  const rows = useMemo(() => searchObjects(all, query), [all, query]);

  return (
    <section aria-label={TITLE[kind]}>
      <h2>{TITLE[kind]}</h2>
      {load.kind === "loading" && <p>Lade Wissensgraph …</p>}
      {load.kind === "failed" && <p role="alert">{load.message}</p>}
      {load.kind === "loaded" && (
        <>
          <input
            type="search"
            aria-label={`${TITLE[kind]} durchsuchen`}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          {rows.length === 0 ? (
            <p className="placeholder">Keine Einträge.</p>
          ) : (
            <table className="knowledge-list">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Klasse</th>
                  <th>Verifikation</th>
                  <th>Vertrauen</th>
                  <th>Quelle</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((o) => (
                  <tr key={o.object_id}>
                    <td>{o.name}</td>
                    <td>{o.object_class}</td>
                    <td>{VERIFICATION_STATUS_LABEL[o.verification_status]}</td>
                    <td>
                      {TRUST_LEVEL_LABEL[o.trust_level]}
                      {o.quarantined ? " (in Quarantäne)" : ""}
                    </td>
                    <td>{o.source_id}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      {kind === "methods" && <MethodStatistics fetchFn={fetchFn} />}
    </section>
  );
}
