import {
  measured,
  parametersOf,
  type Measure,
  type Simulation,
} from "../../simulation";
import { MEASURE_LABEL } from "../SimulationPlot";
import { DataTable } from "../ui/DataTable";

export function SampleTable({
  simulation,
  measure,
}: {
  simulation: Simulation;
  measure: Measure;
}) {
  const names = parametersOf([simulation]);
  return (
    <details>
      <summary>Stichproben als Tabelle ({simulation.samples.length})</summary>
      <div className="simulation-table">
        <DataTable
          columns={["Index", ...names, MEASURE_LABEL[measure], "Behauptung"]}
        >
          <tbody>
            {simulation.samples.map((s) => (
              <tr key={s.index}>
                <td>{s.index}</td>
                {names.map((n) => (
                  <td key={n}>{s.point[n] ?? ""}</td>
                ))}
                <td>
                  {measured(s, measure).join("; ") ||
                    (measure === "roots" ? "keine" : "nicht endlich")}
                </td>
                <td>{s.violates ? "verletzt" : ""}</td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      </div>
    </details>
  );
}
