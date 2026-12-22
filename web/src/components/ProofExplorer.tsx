import { useState } from "react";
import { getRun, listRuns, type RunDetail } from "../api";
import { proofRoute, type ProofRouteView } from "../proofComparison";
import {
  dimensions,
  groupByStatement,
  proofState,
  type ProofState,
  type StatementGroup,
} from "../proofExplorer";
import { loadProjection } from "../state";
import { ProofComparisonView } from "./ProofComparison";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { LoadError } from "./LoadError";

const STATE_LABEL: Record<ProofState, string> = {
  FINISHED: "Fertiger Beweis",
  PARTIAL: "Partieller Beweis",
  NONE: "Kein geprüfter Teil",
};

/** UI §13.2 dimensions per proof, one column per run; no total score. */
export function DimensionTable({
  routes,
  runs,
}: {
  routes: readonly ProofRouteView[];
  runs: readonly RunDetail[];
}) {
  const rows = routes.map((route) =>
    dimensions(
      route,
      runs.find((r) => r.run_id === route.runId),
    ),
  );
  const line = (label: string, cell: (d: (typeof rows)[number]) => string) => (
    <tr>
      <th scope="row">{label}</th>
      {rows.map((d) => (
        <td key={d.runId}>{cell(d)}</td>
      ))}
    </tr>
  );
  return (
    <table aria-label="Vergleich nach Dimensionen">
      <thead>
        <tr>
          <th scope="col">Dimension</th>
          {rows.map((d) => (
            <th scope="col" key={d.runId}>
              <code>{d.runId}</code>
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {line("Formal geprüft", (d) => (d.verified ? "ja" : "nein"))}
        {line("Methoden", (d) => d.methods.join(", ") || "unbekannt")}
        {line("Hilfssätze", (d) => d.lemmas.join(", ") || "keine")}
        {line("Länge (geprüfte Schritte)", (d) => String(d.tactics))}
        {line("Länge (Zeichen ohne Leerraum)", (d) => String(d.characters))}
        {line("Laufzeit (s)", (d) =>
          d.runtimeSeconds === null ? "unbekannt" : String(d.runtimeSeconds),
        )}
        {line("Wiederverwendbar (geprüfte Hilfssätze)", (d) =>
          String(d.verifiedLemmas),
        )}
        {line("Verständlichkeit", () => "nicht gemessen")}
      </tbody>
    </table>
  );
}

/** Proof Explorer page (F-21.05): statements, their proofs and a comparison of one statement. */
export function ProofExplorer({ fetchFn }: { fetchFn: typeof fetch }) {
  const groups = useLoad(
    async (f) => {
      const list = await listRuns(f);
      const runs = await Promise.all(list.runs.map((r) => getRun(r.run_id, f)));
      return groupByStatement(runs);
    },
    fetchFn,
    "",
  );
  const [chosen, setChosen] = useState<StatementGroup | null>(null);
  const comparison = useLoad(
    async (f) => {
      const runs = chosen?.runs ?? [];
      const projections = await Promise.all(
        runs.map((r) => loadProjection(r.run_id, f)),
      );
      return projections.map((p, i) =>
        proofRoute(runs[i]?.run_id ?? "", p.events),
      );
    },
    fetchFn,
    chosen?.statementHash ?? null,
  );

  const open = (group: StatementGroup) => {
    if (group.statementHash === chosen?.statementHash) comparison.reload();
    else setChosen(group);
  };

  return (
    <section aria-label="Proof Explorer">
      <h2>Proof Explorer</h2>
      <p className="placeholder">
        Beweise je Zielaussage. Verglichen werden nur Beweise derselben formalen
        Aussage. Länge ist kein Wahrheitskriterium.
      </p>
      {groups.loading && groups.data === undefined && <p>Lade Beweise …</p>}
      {groups.error !== undefined && (
        <LoadError onRetry={groups.reload}>{errorText(groups.error)}</LoadError>
      )}
      {groups.data?.length === 0 && (
        <p>Keine Runs mit Zielaussage vorhanden.</p>
      )}
      {groups.data?.map((group) => (
        <article key={group.statementHash} aria-label={group.statement}>
          <h3>{group.statement}</h3>
          <ul>
            {group.runs.map((run) => (
              <li key={run.run_id}>
                <code>{run.run_id}</code> · {run.created?.mode} ·{" "}
                {STATE_LABEL[proofState(run)]}
              </li>
            ))}
          </ul>
          <button
            type="button"
            disabled={group.runs.length < 2}
            onClick={() => open(group)}
          >
            Beweise vergleichen
          </button>
        </article>
      ))}
      {comparison.loading && comparison.data === undefined && (
        <p>Lade Vergleich …</p>
      )}
      {comparison.error !== undefined && (
        <LoadError onRetry={comparison.reload}>
          {errorText(comparison.error)}
        </LoadError>
      )}
      {chosen !== null && comparison.data !== undefined && (
        <>
          <ProofComparisonView routes={comparison.data} />
          <DimensionTable routes={comparison.data} runs={chosen.runs} />
        </>
      )}
    </section>
  );
}
