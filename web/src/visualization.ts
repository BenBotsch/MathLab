// Viewmodel of the live visualization (UI §11; F-21.13).
//
// Agents publish `visualization.published` events with data (a LaTeX equation, plot series or
// diagram nodes and edges), never an image. The server validates the payload, but the view does
// not rely on that: every payload is checked again, and one that does not fit becomes an error
// entry shown in its place, so a bad event never breaks the view. Each entry keeps the epistemic
// level the event states; a visualization is evidence or a derivation and is never shown as
// verified, even if a payload claims `FORMALLY_VERIFIED` (the server rejects that, the view marks it).

import type { EventEnvelope } from "./api";

export type VisualizationLevel =
  | "CONJECTURED"
  | "NUMERICALLY_SUPPORTED"
  | "SYMBOLICALLY_DERIVED"
  | "UNRESOLVED";

export const VISUALIZATION_LEVEL_LABEL: Record<VisualizationLevel, string> = {
  CONJECTURED: "Vermutung",
  NUMERICALLY_SUPPORTED: "Numerisch gestützt",
  SYMBOLICALLY_DERIVED: "Symbolisch hergeleitet",
  UNRESOLVED: "Ungeklärt",
};

export interface PlotSeries {
  readonly label: string;
  readonly points: readonly (readonly [number, number])[];
}

export interface DiagramNode {
  readonly id: string;
  readonly label: string;
}

export interface DiagramEdge {
  readonly source: string;
  readonly target: string;
  readonly label: string | null;
}

/** Artifact references of the drawing stored with a plot, one SVG per theme (F-21.18). */
export interface FigureRefs {
  readonly light: string;
  readonly dark: string;
}

interface Common {
  readonly id: string;
  readonly sequence: number;
  readonly title: string;
  readonly explanation: string;
}

export type Visualization =
  | (Common & {
      readonly kind: "equation";
      readonly level: VisualizationLevel;
      readonly equation: string;
    })
  | (Common & {
      readonly kind: "plot";
      readonly level: VisualizationLevel;
      readonly series: readonly PlotSeries[];
      /** `null` if none was stored; the figure is an addition to the data. */
      readonly figure: FigureRefs | null;
    })
  | (Common & {
      readonly kind: "diagram";
      readonly level: VisualizationLevel;
      readonly nodes: readonly DiagramNode[];
      readonly edges: readonly DiagramEdge[];
    })
  | (Common & { readonly kind: "invalid"; readonly error: string });

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

const text = (v: unknown): v is string => typeof v === "string" && v !== "";

const LEVELS = Object.keys(VISUALIZATION_LEVEL_LABEL);

function series(raw: unknown): PlotSeries[] | string {
  if (!Array.isArray(raw) || raw.length === 0) return "Keine Datenreihe";
  const out: PlotSeries[] = [];
  for (const s of raw) {
    if (!isRecord(s) || !text(s.label) || !Array.isArray(s.points))
      return "Ungültige Datenreihe";
    const points: [number, number][] = [];
    for (const p of s.points) {
      if (
        !Array.isArray(p) ||
        p.length !== 2 ||
        !p.every((n) => typeof n === "number" && Number.isFinite(n))
      )
        return `Ungültiger Datenpunkt in „${s.label}“`;
      points.push([p[0] as number, p[1] as number]);
    }
    if (points.length === 0) return `Reihe „${s.label}“ ist leer`;
    out.push({ label: s.label, points });
  }
  return out;
}

const ARTIFACT_REF = /^sha256:[0-9a-f]{64}$/;

function figure(raw: unknown): FigureRefs | null {
  const isRef = (v: unknown): v is string =>
    typeof v === "string" && ARTIFACT_REF.test(v);
  return isRecord(raw) && isRef(raw.light) && isRef(raw.dark)
    ? { light: raw.light, dark: raw.dark }
    : null;
}

function diagram(
  rawNodes: unknown,
  rawEdges: unknown,
): { nodes: DiagramNode[]; edges: DiagramEdge[] } | string {
  if (!Array.isArray(rawNodes) || rawNodes.length === 0) return "Keine Knoten";
  const nodes: DiagramNode[] = [];
  for (const n of rawNodes) {
    if (!isRecord(n) || !text(n.node_id) || !text(n.label))
      return "Ungültiger Knoten";
    if (nodes.some((m) => m.id === n.node_id))
      return `Knoten „${n.node_id}“ doppelt`;
    nodes.push({ id: n.node_id, label: n.label });
  }
  const edges: DiagramEdge[] = [];
  for (const e of Array.isArray(rawEdges) ? rawEdges : []) {
    if (!isRecord(e) || !text(e.source) || !text(e.target))
      return "Ungültige Kante";
    const ids = nodes.map((n) => n.id);
    if (!ids.includes(e.source) || !ids.includes(e.target))
      return "Kante verweist auf einen unbekannten Knoten";
    edges.push({
      source: e.source,
      target: e.target,
      label: text(e.label) ? e.label : null,
    });
  }
  return { nodes, edges };
}

/** One entry of an event, or `null` if it is not a visualization event. */
export function parseVisualization(e: EventEnvelope): Visualization | null {
  if (e.type !== "visualization.published") return null;
  const p: unknown = e.payload;
  const id = isRecord(p) && text(p.visualization_id) ? p.visualization_id : "";
  const common = {
    id: id || `event-${e.sequence}`,
    sequence: e.sequence,
    title: isRecord(p) && text(p.title) ? p.title : "Visualisierung",
    explanation:
      isRecord(p) && typeof p.explanation === "string" ? p.explanation : "",
  };
  const invalid = (error: string): Visualization => ({
    ...common,
    kind: "invalid",
    error,
  });
  if (!isRecord(p)) return invalid("Nutzdaten fehlen");
  const level = p.epistemic_level;
  if (typeof level !== "string" || !LEVELS.includes(level))
    return invalid(
      "Erkenntnisstufe fehlt oder ist für eine Visualisierung nicht zulässig",
    );
  const lv = level as VisualizationLevel;
  if (p.kind === "equation") {
    return text(p.equation)
      ? { ...common, kind: "equation", level: lv, equation: p.equation }
      : invalid("Gleichung fehlt");
  }
  if (p.kind === "plot") {
    const s = series(p.series);
    return typeof s === "string"
      ? invalid(s)
      : {
          ...common,
          kind: "plot",
          level: lv,
          series: s,
          figure: figure(p.figure),
        };
  }
  if (p.kind === "diagram") {
    const d = diagram(p.nodes, p.edges);
    return typeof d === "string"
      ? invalid(d)
      : { ...common, kind: "diagram", level: lv, ...d };
  }
  return invalid("Unbekannte Art der Visualisierung");
}

/** Visualizations in event order; a repeated ID replaces the earlier entry (an update). */
export function visualizationsOf(
  events: readonly EventEnvelope[],
): Visualization[] {
  const byId = new Map<string, Visualization>();
  for (const e of events) {
    const v = parseVisualization(e);
    if (v === null) continue;
    byId.delete(v.id);
    byId.set(v.id, v);
  }
  return [...byId.values()];
}

/** Axis extent of all series, widened when flat so the scale never divides by zero. */
export function plotExtent(all: readonly PlotSeries[]): {
  x: [number, number];
  y: [number, number];
} {
  const pts = all.flatMap((s) => s.points);
  const ext = (i: 0 | 1): [number, number] => {
    const vs = pts.map((p) => p[i]);
    const lo = Math.min(...vs);
    const hi = Math.max(...vs);
    return lo === hi ? [lo - 1, hi + 1] : [lo, hi];
  };
  return { x: ext(0), y: ext(1) };
}

/** Layer of every diagram node: the longest path from a source node (cycles are cut). */
export function diagramLayers(
  nodes: readonly DiagramNode[],
  edges: readonly DiagramEdge[],
): Map<string, number> {
  const layer = new Map(nodes.map((n) => [n.id, 0]));
  for (let pass = 0; pass < nodes.length; pass++) {
    let changed = false;
    for (const e of edges) {
      const next = (layer.get(e.source) ?? 0) + 1;
      if (next > (layer.get(e.target) ?? 0) && next < nodes.length) {
        layer.set(e.target, next);
        changed = true;
      }
    }
    if (!changed) break;
  }
  return layer;
}
