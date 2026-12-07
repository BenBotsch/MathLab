import { useEffect, useState } from "react";
import { ApiRequestError, getRun, listRuns, type RunDetail } from "../api";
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

const STATE_LABEL: Record<ProofState, string> = {
  FINISHED: "Fertiger Beweis",
  PARTIAL: "Partieller Beweis",
  NONE: "Kein geprüfter Teil",
};

function failure(err: unknown): string {
  return err instanceof ApiRequestError
    ? `${err.error}: ${err.message}`
    : "Backend nicht erreichbar";
}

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

type Comparison =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "failed"; message: string }
  | { kind: "loaded"; group: StatementGroup; routes: ProofRouteView[] };

/** Proof Explorer page (F-21.05): statements, their proofs and a comparison of one statement. */
export function ProofExplorer({ fetchFn }: { fetchFn: typeof fetch }) {
  const [groups, setGroups] = useState<
    | { kind: "loading" }
    | { kind: "failed"; message: string }
    | { kind: "loaded"; groups: StatementGroup[] }
  >({ kind: "loading" });
  const [comparison, setComparison] = useState<Comparison>({ kind: "idle" });

  useEffect(() => {
    let active = true;
    listRuns(fetchFn)
      .then((list) =>
        Promise.all(list.runs.map((r) => getRun(r.run_id, fetchFn))),
      )
      .then(
        (runs) =>
          active &&
          setGroups({ kind: "loaded", groups: groupByStatement(runs) }),
        (err: unknown) =>
          active && setGroups({ kind: "failed", message: failure(err) }),
      );
    return () => {
      active = false;
    };
  }, [fetchFn]);

  const open = (group: StatementGroup) => {
    setComparison({ kind: "loading" });
    Promise.all(group.runs.map((r) => loadProjection(r.run_id, fetchFn))).then(
      (projections) =>
        setComparison({
          kind: "loaded",
          group,
          routes: projections.map((p, i) =>
            proofRoute(group.runs[i]?.run_id ?? "", p.events),
          ),
        }),
      (err: unknown) =>
        setComparison({ kind: "failed", message: failure(err) }),
    );
  };

  return (
    <section aria-label="Proof Explorer">
      <h2>Proof Explorer</h2>
      <p className="placeholder">
        Beweise je Zielaussage. Verglichen werden nur Beweise derselben formalen
        Aussage. Länge ist kein Wahrheitskriterium.
      </p>
      {groups.kind === "loading" && <p>Lade Beweise …</p>}
      {groups.kind === "failed" && <p role="alert">{groups.message}</p>}
      {groups.kind === "loaded" && groups.groups.length === 0 && (
        <p>Keine Runs mit Zielaussage vorhanden.</p>
      )}
      {groups.kind === "loaded" &&
        groups.groups.map((group) => (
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
      {comparison.kind === "loading" && <p>Lade Vergleich …</p>}
      {comparison.kind === "failed" && <p role="alert">{comparison.message}</p>}
      {comparison.kind === "loaded" && (
        <>
          <ProofComparisonView routes={comparison.routes} />
          <DimensionTable
            routes={comparison.routes}
            runs={comparison.group.runs}
          />
        </>
      )}
    </section>
  );
}
