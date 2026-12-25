import { useState } from "react";
import { plotExtent, type PlotSeries } from "../visualization";

const WIDTH = 440;
const HEIGHT = 260;
const LEFT = 56;
const RIGHT = 16;
const TOP = 16;
const BOTTOM = 36;
const TICKS = 4;
/** Marker shapes by series, so series differ by more than colour. */
const SHAPES = ["circle", "square", "triangle"] as const;
const GLYPHS = ["●", "■", "▲"] as const;
const short = (v: number): string => String(Number(v.toPrecision(5)));

interface Dot {
  readonly series: string;
  readonly x: number;
  readonly y: number;
  readonly sx: number;
  readonly sy: number;
}

/**
 * Interactive plot of numerical series as SVG: points are focusable and hovering or focusing one
 * shows its values. Plotted data is evidence and keeps its level (shown by the surrounding card).
 */
export function VisualizationPlot({
  series,
  title,
}: {
  series: readonly PlotSeries[];
  title: string;
}) {
  const [active, setActive] = useState<Dot | null>(null);
  const { x, y } = plotExtent(series);
  const sx = (v: number) =>
    LEFT + ((v - x[0]) / (x[1] - x[0])) * (WIDTH - LEFT - RIGHT);
  const sy = (v: number) =>
    HEIGHT - BOTTOM - ((v - y[0]) / (y[1] - y[0])) * (HEIGHT - BOTTOM - TOP);
  const ticks = (e: [number, number]) =>
    Array.from(
      { length: TICKS + 1 },
      (_, i) => e[0] + ((e[1] - e[0]) * i) / TICKS,
    );
  return (
    <figure className="viz-plot">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`Plot: ${title}`}
      >
        {ticks(x).map((t) => (
          <text key={`x${t}`} x={sx(t)} y={HEIGHT - 16} textAnchor="middle">
            {short(t)}
          </text>
        ))}
        {ticks(y).map((t) => (
          <text key={`y${t}`} x={LEFT - 6} y={sy(t) + 4} textAnchor="end">
            {short(t)}
          </text>
        ))}
        <line
          x1={LEFT}
          y1={HEIGHT - BOTTOM}
          x2={WIDTH - RIGHT}
          y2={HEIGHT - BOTTOM}
        />
        <line x1={LEFT} y1={TOP} x2={LEFT} y2={HEIGHT - BOTTOM} />
        {series.map((s, i) => (
          <g key={s.label} className={`viz-series viz-series-${i % 3}`}>
            <polyline
              fill="none"
              points={s.points
                .map(([px, py]) => `${sx(px)},${sy(py)}`)
                .join(" ")}
            />
            {s.points.map(([px, py]) => {
              const dot: Dot = {
                series: s.label,
                x: px,
                y: py,
                sx: sx(px),
                sy: sy(py),
              };
              const shape = SHAPES[i % SHAPES.length];
              const common = {
                tabIndex: 0,
                role: "img",
                "aria-label": `${s.label}: x = ${short(px)}, y = ${short(py)}`,
                onMouseEnter: () => setActive(dot),
                onMouseLeave: () => setActive(null),
                onFocus: () => setActive(dot),
                onBlur: () => setActive(null),
              };
              const key = `${px},${py}`;
              return shape === "circle" ? (
                <circle key={key} cx={dot.sx} cy={dot.sy} r={4} {...common} />
              ) : shape === "square" ? (
                <rect
                  key={key}
                  x={dot.sx - 4}
                  y={dot.sy - 4}
                  width={8}
                  height={8}
                  {...common}
                />
              ) : (
                <polygon
                  key={key}
                  points={`${dot.sx},${dot.sy - 5} ${dot.sx - 5},${dot.sy + 4} ${dot.sx + 5},${dot.sy + 4}`}
                  {...common}
                />
              );
            })}
          </g>
        ))}
      </svg>
      <figcaption>
        {series.map((s, i) => (
          <span key={s.label} className="viz-legend">
            <span className={`viz-series-${i % 3}`} aria-hidden="true">
              {GLYPHS[i % GLYPHS.length]}
            </span>{" "}
            {s.label}
          </span>
        ))}
      </figcaption>
      <output className="viz-readout">
        {active === null
          ? "Punkt wählen oder darauf zeigen"
          : `${active.series}: x = ${short(active.x)}, y = ${short(active.y)}`}
      </output>
    </figure>
  );
}
