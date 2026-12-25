import {
  diagramLayers,
  type DiagramEdge,
  type DiagramNode,
} from "../visualization";

const BOX_W = 120;
const BOX_H = 34;
const GAP_X = 96;
const GAP_Y = 18;

/** Derivation graph as layered SVG: arrows point from premise to conclusion, left to right. */
export function VisualizationDiagram({
  nodes,
  edges,
  title,
}: {
  nodes: readonly DiagramNode[];
  edges: readonly DiagramEdge[];
  title: string;
}) {
  const layers = diagramLayers(nodes, edges);
  const rowOf = new Map<string, number>();
  const used = new Map<number, number>();
  for (const n of nodes) {
    const layer = layers.get(n.id) ?? 0;
    const row = used.get(layer) ?? 0;
    used.set(layer, row + 1);
    rowOf.set(n.id, row);
  }
  const pos = (id: string) => ({
    x: (layers.get(id) ?? 0) * (BOX_W + GAP_X) + 8,
    y: (rowOf.get(id) ?? 0) * (BOX_H + GAP_Y) + 8,
  });
  const width =
    (Math.max(...layers.values()) + 1) * (BOX_W + GAP_X) - GAP_X + 16;
  const height = Math.max(...used.values()) * (BOX_H + GAP_Y) - GAP_Y + 16;
  return (
    <svg
      className="viz-diagram"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={`Diagramm: ${title}`}
    >
      <defs>
        <marker
          id="viz-arrow"
          markerWidth="8"
          markerHeight="8"
          refX="7"
          refY="4"
          orient="auto"
        >
          <path d="M0 0L8 4L0 8z" />
        </marker>
      </defs>
      {edges.map((e) => {
        const a = pos(e.source);
        const b = pos(e.target);
        return (
          <g key={`${e.source}>${e.target}`}>
            <line
              x1={a.x + BOX_W}
              y1={a.y + BOX_H / 2}
              x2={b.x}
              y2={b.y + BOX_H / 2}
              markerEnd="url(#viz-arrow)"
            />
            {e.label !== null && (
              <text
                x={(a.x + BOX_W + b.x) / 2}
                y={(a.y + b.y) / 2 + BOX_H / 2 - 4}
                textAnchor="middle"
              >
                {e.label}
              </text>
            )}
          </g>
        );
      })}
      {nodes.map((n) => {
        const p = pos(n.id);
        return (
          <g key={n.id}>
            <rect x={p.x} y={p.y} width={BOX_W} height={BOX_H} rx={6} />
            <text
              x={p.x + BOX_W / 2}
              y={p.y + BOX_H / 2 + 4}
              textAnchor="middle"
            >
              {n.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
