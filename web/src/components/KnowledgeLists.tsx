import { useMemo, useState } from "react";
import { getKnowledgeGraph } from "../api";
import { listObjects, searchObjects, type ListKind } from "../knowledgeLists";
import { MethodStatistics } from "./MethodStatistics";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { TRUST_LEVEL_LABEL, VERIFICATION_STATUS_LABEL } from "../statusLabels";
import { DataTable } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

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
  const { data, error, reload } = useLoad(getKnowledgeGraph, fetchFn, "");
  const [query, setQuery] = useState("");

  const all = useMemo(
    () => (data === undefined ? [] : listObjects(data, kind)),
    [data, kind],
  );
  const rows = useMemo(() => searchObjects(all, query), [all, query]);

  return (
    <Panel label={TITLE[kind]} level={2}>
      {error !== undefined && (
        <ErrorState onRetry={reload}>{errorText(error)}</ErrorState>
      )}
      {data === undefined && error === undefined && <p>Lade Wissensgraph …</p>}
      {data !== undefined && (
        <>
          <input
            type="search"
            aria-label={`${TITLE[kind]} durchsuchen`}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          {rows.length === 0 ? (
            <EmptyState>Keine Einträge.</EmptyState>
          ) : (
            <DataTable
              className="knowledge-list"
              columns={[
                "Name",
                "Klasse",
                "Verifikation",
                "Vertrauen",
                "Quelle",
              ]}
            >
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
            </DataTable>
          )}
        </>
      )}
      {kind === "methods" && <MethodStatistics fetchFn={fetchFn} />}
    </Panel>
  );
}
