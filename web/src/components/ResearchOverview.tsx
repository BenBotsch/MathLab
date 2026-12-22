import { useState } from "react";
import { getOverview, type OverviewResponse } from "../api";
import { COLUMNS, filterRows, groupByProject } from "../overview";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { RunLink } from "./RunLink";
import { RUN_STATUS_LABEL } from "../statusLabels";
import { Button } from "./ui/Button";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";
import { DataTable } from "./ui/DataTable";

const WARNING_LABEL: Record<
  OverviewResponse["warnings"][number]["code"],
  string
> = {
  RUN_FAILED: RUN_STATUS_LABEL.FAILED,
  RUN_PAUSED: RUN_STATUS_LABEL.PAUSED,
  BUDGET_EXHAUSTED: "Budgetgrenze erreicht",
};

/**
 * Research Overview (UI §2.1, §13.1; F-15.11): success metrics, warnings, active runs and one row
 * per problem with a filter for every column. The recommended action is a fixed rule of the
 * backend and is labelled as such; no model proposes it. As soon as one problem has a project
 * name, the rows are grouped by project (F-15.16); a filter does not change that.
 */
export function ResearchOverview({
  fetchFn,
  onOpenRun,
}: {
  fetchFn: typeof fetch;
  onOpenRun: (runId: string) => void;
}) {
  const { data, error, reload } = useLoad(getOverview, fetchFn, "");
  const [filters, setFilters] = useState<Record<string, string>>({});

  if (error !== undefined)
    return <ErrorState onRetry={reload}>{errorText(error)}</ErrorState>;
  if (data === undefined) return <p>Lade Übersicht …</p>;
  const { problems, active_runs, warnings, success } = data;
  const rows = filterRows(problems, filters);
  const grouped = problems.some((p) => p.projects.length > 0);
  const groups = grouped
    ? groupByProject(rows)
    : [{ key: "all", label: null, rows }];

  return (
    <div className="research-overview">
      <h2>Research Overview</h2>
      <section aria-label="Erfolgsmetriken">
        <dl className="overview-metrics">
          <dt>Probleme bewiesen</dt>
          <dd>
            {success.problems_proved}/{success.problems}
          </dd>
          <dt>Runs mit Beweis</dt>
          <dd>
            {success.runs_with_proof}/{success.runs}
          </dd>
          <dt>Verifizierte Lemmata</dt>
          <dd>{success.verified_lemmas}</dd>
          <dt>Geprüfte Gegenbeispiele</dt>
          <dd>{success.checked_counterexamples}</dd>
        </dl>
      </section>

      <Panel label="Warnungen" level={3}>
        {warnings.length === 0 ? (
          <EmptyState>Keine Warnungen.</EmptyState>
        ) : (
          <ul>
            {warnings.map((w) => (
              <li key={`${w.code}-${w.run_id}`}>
                <strong>{WARNING_LABEL[w.code]}</strong> {w.message}{" "}
                <Button
                  className="run-select"
                  onClick={() => onOpenRun(w.run_id)}
                >
                  <code>{w.run_id}</code>
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel label="Aktive Runs" level={3}>
        {active_runs.length === 0 ? (
          <EmptyState>Keine aktiven Runs.</EmptyState>
        ) : (
          <ul>
            {active_runs.map((r) => (
              <li key={r.run_id}>
                <Button
                  className="run-select"
                  onClick={() => onOpenRun(r.run_id)}
                >
                  {r.title}
                </Button>{" "}
                {RUN_STATUS_LABEL[r.status]} · {r.agents_active} Agenten aktiv
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel label="Probleme" level={3}>
        <DataTable
          columns={COLUMNS.map((c) => c.label)}
          filters={
            <tr>
              {COLUMNS.map((c) => (
                <th key={c.key} scope="col">
                  <input
                    type="search"
                    aria-label={`Filter ${c.label}`}
                    value={filters[c.key] ?? ""}
                    onChange={(e) =>
                      setFilters({ ...filters, [c.key]: e.target.value })
                    }
                  />
                </th>
              ))}
            </tr>
          }
        >
          {groups.map((group) => (
            <tbody key={group.key}>
              {group.label !== null && (
                <tr>
                  <th scope="rowgroup" colSpan={COLUMNS.length}>
                    Projekt: {group.label}
                  </th>
                </tr>
              )}
              {group.rows.map((row) => (
                <tr key={row.problem_id}>
                  {COLUMNS.map((c) => (
                    <td key={c.key}>
                      {c.key === "title" && row.latest_run_id !== null ? (
                        <RunLink
                          runId={row.latest_run_id}
                          title="Zum letzten Run"
                        >
                          {c.text(row)}
                        </RunLink>
                      ) : c.key === "insight" && row.last_insight !== null ? (
                        // May be another run than the latest one.
                        <RunLink
                          runId={row.last_insight.run_id}
                          title="Zum Run der Erkenntnis"
                        >
                          {c.text(row)}
                        </RunLink>
                      ) : (
                        c.text(row)
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          ))}
        </DataTable>
        {rows.length === 0 && (
          <EmptyState>Kein Problem passt zu den Filtern.</EmptyState>
        )}
      </Panel>
    </div>
  );
}
