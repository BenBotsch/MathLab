import {
  VISUALIZATION_LEVEL_LABEL,
  visualizationsOf,
  type Visualization,
} from "../visualization";
import { eventsUntil } from "../replay";
import { useRunEvents } from "../useRunEvents";
import { Latex } from "./Latex";
import { VisualizationDiagram } from "./VisualizationDiagram";
import { VisualizationPlot } from "./VisualizationPlot";

function Card({ v }: { v: Visualization }) {
  if (v.kind === "invalid")
    return (
      <article className="viz-card viz-invalid" aria-label={v.title}>
        <h4>{v.title}</h4>
        <p role="alert">Visualisierung nicht darstellbar: {v.error}</p>
      </article>
    );
  return (
    <article className="viz-card" aria-label={v.title}>
      <h4>
        {v.title}{" "}
        <span className="viz-level" data-level={v.level}>
          {VISUALIZATION_LEVEL_LABEL[v.level]}
        </span>
      </h4>
      {v.explanation !== "" && <p>{v.explanation}</p>}
      {v.kind === "equation" ? (
        <Latex source={v.equation} />
      ) : v.kind === "plot" ? (
        <VisualizationPlot series={v.series} title={v.title} />
      ) : (
        <VisualizationDiagram nodes={v.nodes} edges={v.edges} title={v.title} />
      )}
      <p className="viz-note" role="note">
        Keine formale Prüfung: Erkenntnisstufe{" "}
        {VISUALIZATION_LEVEL_LABEL[v.level]}.
      </p>
    </article>
  );
}

/**
 * Live view of what agents publish while they work (F-21.13): equations, plots and diagrams with
 * their explanation, newest last. It follows the event stream, so a new entry appears without a
 * reload, and it follows the replay point like every view.
 */
export function LiveVisualization({
  runId,
  fetchFn,
  at,
}: {
  runId: string;
  fetchFn: typeof fetch;
  at: number | null;
}) {
  const events = useRunEvents(runId, fetchFn);
  if (events.kind === "loading") return <p>Lade Visualisierungen …</p>;
  if (events.kind === "failed")
    return <p role="alert">Visualisierungen nicht ladbar.</p>;
  const items = visualizationsOf(eventsUntil(events.events, at));
  return (
    <section className="live-visualization" aria-label="Live-Visualisierung">
      <h3>Live-Visualisierung</h3>
      {items.length === 0 ? (
        <p className="placeholder">Noch keine Visualisierung veröffentlicht.</p>
      ) : (
        items.map((v) => <Card key={v.id} v={v} />)
      )}
    </section>
  );
}
