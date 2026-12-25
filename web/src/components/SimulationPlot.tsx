import { useState, type PointerEvent } from "react";
import {
  measured,
  type Extent,
  type MarkKind,
  type Measure,
  type Sample,
  type Simulation,
} from "../simulation";

const WIDTH = 440;
const HEIGHT = 260;
const LEFT = 64;
const RIGHT = 16;
const TOP = 20;
const BOTTOM = 40;
const TICKS = 4;

export const MEASURE_LABEL: Record<Measure, string> = {
  value: "Wert",
  roots: "Reelle Nullstellen",
  compare: "Vergleichswert",
};

export const MARK_LABEL: Record<MarkKind, string> = {
  critical: "Kritischer Parameter",
  "sign-change": "Vorzeichenwechsel",
  discontinuity: "Diskontinuität",
};

/** Number for axes and readouts; the table shows full precision. */
const short = (value: number): string => String(Number(value.toPrecision(5)));

export function sampleText(sample: Sample, measure: Measure): string {
  const point = Object.entries(sample.point).map(
    ([name, value]) => `${name} = ${short(value)}`,
  );
  const values = measured(sample, measure);
  const text =
    values.length > 0
      ? values.map(short).join("; ")
      : measure === "roots"
        ? "keine"
        : "nicht endlich";
  return `${point.join(", ")} · ${MEASURE_LABEL[measure]}: ${text}${sample.violates ? " · verletzt die Behauptung" : ""}`;
}

interface Dot {
  readonly sample: Sample;
  readonly x: number;
  readonly y: number;
  readonly value: number;
}

/**
 * One simulation as an SVG plot: one measure over one parameter, or over two parameters with the
 * measure as colour (one hue, stronger means larger). Findings are marked by shape, not by colour
 * alone. The extents come from outside so that comparable simulations share their axes.
 */
export function SimulationPlot({
  simulation,
  xName,
  yName,
  measure,
  xExtent,
  yExtent,
  valueExtent,
}: {
  simulation: Simulation;
  xName: string;
  /** Second parameter; `null` plots the measure on the y axis. */
  yName: string | null;
  measure: Measure;
  xExtent: Extent;
  yExtent: Extent;
  valueExtent: Extent;
}) {
  const [hovered, setHovered] = useState<Dot | null>(null);
  const scale =
    ([low, high]: Extent, from: number, to: number) =>
    (v: number) =>
      from + ((v - low) / (high - low)) * (to - from);
  const sx = scale(xExtent, LEFT, WIDTH - RIGHT);
  const sy = scale(yExtent, HEIGHT - BOTTOM, TOP);
  const strength = scale(valueExtent, 20, 100);

  const dotsOf = (sample: Sample): Dot[] => {
    const x = sample.point[xName];
    if (x === undefined) return [];
    return measured(sample, measure).flatMap((value) => {
      const y = yName === null ? value : sample.point[yName];
      return y === undefined ? [] : [{ sample, x: sx(x), y: sy(y), value }];
    });
  };
  const dots = simulation.samples.flatMap(dotsOf);
  const marks = simulation.markParameter === xName ? simulation.marks : [];
  const gaps = marks.filter((m) => m.kind === "discontinuity");
  // A sign change across a pole is the discontinuity itself; its line would hide the other one.
  const drawn = marks.filter(
    (m) =>
      m.kind !== "sign-change" ||
      !gaps.some((g) => g.high >= m.low && g.low <= m.high),
  );

  // Samples on a grid form a line; random points and roots do not.
  const experiment = simulation.settings?.experiment;
  const line: string[] = [];
  if (
    yName === null &&
    measure !== "roots" &&
    experiment !== undefined &&
    experiment !== "sample"
  ) {
    let previous: { dot: Dot; at: number } | null = null;
    for (const sample of simulation.samples) {
      const dot = dotsOf(sample)[0];
      const at = sample.point[xName];
      if (dot === undefined || at === undefined) {
        previous = null;
        continue;
      }
      const from: number | undefined = previous?.at;
      if (
        previous === null ||
        gaps.some((g) => from !== undefined && g.high >= from && g.low <= at)
      )
        line.push(`M${dot.x} ${dot.y}`);
      // A root count jumps; a slanted line would suggest values in between.
      else if (experiment === "real_root_count")
        line.push(`H${(previous.dot.x + dot.x) / 2}V${dot.y}H${dot.x}`);
      else line.push(`L${dot.x} ${dot.y}`);
      previous = { dot, at };
    }
  }
  const extremes =
    measure === "value"
      ? (["minimum", "maximum"] as const).flatMap((kind) => {
          const sample = simulation[kind];
          const dot = sample === null ? undefined : dotsOf(sample)[0];
          return dot === undefined ? [] : [{ kind, dot }];
        })
      : [];
  const notFinite =
    yName === null && measure !== "roots"
      ? simulation.samples.flatMap((sample) => {
          const x = sample.point[xName];
          return x !== undefined && measured(sample, measure).length === 0
            ? [{ sample, x: sx(x) }]
            : [];
        })
      : [];
  const ticks = ([low, high]: Extent) =>
    Array.from(
      { length: TICKS + 1 },
      (_, i) => low + ((high - low) * i) / TICKS,
    );
  const title = `${MEASURE_LABEL[measure]} über ${xName}${yName === null ? "" : ` und ${yName}`}`;

  const hover = (event: PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    if (box.width === 0) return;
    const x = ((event.clientX - box.left) / box.width) * WIDTH;
    const y = ((event.clientY - box.top) / box.height) * HEIGHT;
    let best: Dot | null = null;
    let distance = 40;
    for (const dot of [...dots, ...extremes.map((e) => e.dot)]) {
      const d = Math.hypot(dot.x - x, dot.y - y);
      if (d < distance) [best, distance] = [dot, d];
    }
    setHovered(best);
  };

  return (
    <figure className="simulation-plot">
      <figcaption>{title}</figcaption>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${title}, ${simulation.samples.length} Stichproben`}
        onPointerMove={hover}
        onPointerLeave={() => setHovered(null)}
      >
        {ticks(yExtent).map((v) => (
          <g key={v}>
            <line
              className="plot-grid"
              x1={LEFT}
              x2={WIDTH - RIGHT}
              y1={sy(v)}
              y2={sy(v)}
            />
            <text x={LEFT - 6} y={sy(v)} textAnchor="end" dy="0.35em">
              {short(v)}
            </text>
          </g>
        ))}
        {ticks(xExtent).map((v, i) => (
          <text
            key={v}
            x={sx(v)}
            y={HEIGHT - BOTTOM + 16}
            textAnchor={i === TICKS ? "end" : "middle"}
          >
            {short(v)}
          </text>
        ))}
        <text x={(LEFT + WIDTH - RIGHT) / 2} y={HEIGHT - 6} textAnchor="middle">
          {xName}
        </text>
        {yName !== null && (
          <text x={LEFT} y={TOP - 8}>
            {yName}
          </text>
        )}
        {drawn.map((m, i) => {
          const x = sx((m.low + m.high) / 2);
          return (
            <path
              key={i}
              className="plot-mark"
              data-mark={m.kind}
              d={`M${x} ${TOP}V${HEIGHT - BOTTOM}`}
            >
              <title>
                {`${MARK_LABEL[m.kind]} zwischen ${m.low} und ${m.high}`}
              </title>
            </path>
          );
        })}
        {line.length > 0 && <path className="plot-line" d={line.join("")} />}
        {dots.map((d, i) =>
          d.sample.violates ? (
            <path
              key={i}
              className="plot-violation"
              d={`M${d.x - 4} ${d.y - 4}l8 8m0 -8l-8 8`}
            />
          ) : line.length > 0 ? null : (
            <circle
              key={i}
              className="plot-dot"
              cx={d.x}
              cy={d.y}
              r={yName === null ? 4 : 6}
              style={
                yName === null
                  ? undefined
                  : {
                      fill: `color-mix(in srgb, var(--color-primary) ${strength(d.value)}%, var(--color-surface))`,
                    }
              }
            />
          ),
        )}
        {notFinite.map(({ sample, x }) => (
          <path
            key={sample.index}
            className="plot-undefined"
            d={`M${x} ${HEIGHT - BOTTOM}v-8`}
          >
            <title>{sampleText(sample, measure)}</title>
          </path>
        ))}
        {extremes.map(({ kind, dot: { x, y } }) => (
          <path
            key={kind}
            className="plot-extreme"
            data-extreme={kind}
            d={
              kind === "maximum"
                ? `M${x - 6} ${y + 5}h12l-6 -10z`
                : `M${x - 6} ${y - 5}h12l-6 10z`
            }
          />
        ))}
        {hovered && (
          <circle className="plot-hover" cx={hovered.x} cy={hovered.y} r={8} />
        )}
      </svg>
      <p className="plot-readout">
        {hovered
          ? sampleText(hovered.sample, measure)
          : yName === null
            ? "Zeiger auf einen Punkt bewegen, um Werte zu lesen."
            : `Farbe: ${short(valueExtent[0])} (schwach) bis ${short(valueExtent[1])} (kräftig)`}
      </p>
    </figure>
  );
}
