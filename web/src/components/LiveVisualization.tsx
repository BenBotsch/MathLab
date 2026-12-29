import {
  VISUALIZATION_LEVEL_LABEL,
  visualizationsOf,
  type Visualization,
} from "../visualization";
import { eventsUntil } from "../replay";
import { useRunEvents } from "../useRunEvents";
import { Latex } from "./Latex";
import { Disclosure } from "./nodeInspector/WhyValid";
import { StoredFigure } from "./StoredFigure";
import { VisualizationDiagram } from "./VisualizationDiagram";
import { VisualizationPlot } from "./VisualizationPlot";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

function Card({ v, fetchFn }: { v: Visualization; fetchFn: typeof fetch }) {
  if (v.kind === "invalid")
    return (
      <article className="viz-card viz-invalid" aria-label={v.title}>
        <h4>{v.title}</h4>
        <ErrorState>Visualisierung nicht darstellbar: {v.error}</ErrorState>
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
        <>
          <VisualizationPlot series={v.series} title={v.title} />
          {v.figure !== null && (
            <Disclosure summary="Gespeicherte Abbildung">
              <StoredFigure
                figure={v.figure}
                id={v.id}
                title={v.title}
                fetchFn={fetchFn}
              />
            </Disclosure>
          )}
        </>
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
    return <ErrorState>Visualisierungen nicht ladbar.</ErrorState>;
  const items = visualizationsOf(eventsUntil(events.events, at));
  return (
    <Panel className="live-visualization" label="Live-Visualisierung" level={3}>
      {items.length === 0 ? (
        <EmptyState>Noch keine Visualisierung veröffentlicht.</EmptyState>
      ) : (
        items.map((v) => <Card key={v.id} v={v} fetchFn={fetchFn} />)
      )}
    </Panel>
  );
}
