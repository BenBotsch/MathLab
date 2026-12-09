import type { ArchivedSpan, EventEnvelope } from "./api";

/** Trace ids of the events of one agent execution, in first-seen order (F-18.05). */
export function executionTraceIds(
  events: readonly EventEnvelope[],
  executionId: string,
): string[] {
  const ids: string[] = [];
  for (const e of events) {
    if (e.payload.execution_id !== executionId) continue;
    if (!ids.includes(e.trace_id)) ids.push(e.trace_id);
  }
  return ids;
}

/** One span of an execution with its depth below the execution's tool span. */
export interface ExecutionSpan {
  span: ArchivedSpan;
  depth: number;
  /** Proof node the span names; `null` if it names none. */
  proofNodeId: string | null;
}

/**
 * Spans of one agent execution (F-18.05): the spans tagged with its `execution_id` (the tool
 * spans) and every span below them, e.g. the Lean check inside a tool call. The nested spans carry
 * no `execution_id` of their own, so they are found over `parent_span_id`. Order is export order,
 * each child after its parent.
 */
export function executionSpans(
  spans: readonly ArchivedSpan[],
  executionId: string,
): ExecutionSpan[] {
  const children = new Map<string, ArchivedSpan[]>();
  for (const s of spans) {
    if (s.parent_span_id === null) continue;
    const list = children.get(s.parent_span_id) ?? [];
    list.push(s);
    children.set(s.parent_span_id, list);
  }
  const result: ExecutionSpan[] = [];
  const seen = new Set<string>();
  const visit = (s: ArchivedSpan, depth: number) => {
    if (seen.has(s.span_id)) return;
    seen.add(s.span_id);
    const node = s.attributes.proof_node_id;
    result.push({
      span: s,
      depth,
      proofNodeId: typeof node === "string" && node !== "" ? node : null,
    });
    for (const c of children.get(s.span_id) ?? []) visit(c, depth + 1);
  };
  for (const s of spans)
    if (s.attributes.execution_id === executionId) visit(s, 0);
  return result;
}

/** Duration of a span in milliseconds, rounded. */
export function spanDurationMs(span: ArchivedSpan): number {
  return Math.round(Date.parse(span.end) - Date.parse(span.start));
}
