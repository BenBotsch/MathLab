// Interactions with the knowledge graph (UI §6.3; F-21.02), computed from the graph response.
//
// Every function reads only what `GET /knowledge-graph` returns and adds no status: an edge
// counts as verified under the rule of `isVerifiedEdge`, and a relation that is not verified and
// not a similarity is shown as a hypothesis (UI §6.2). Possible premises come from their own
// endpoint (`components/PossiblePremises.tsx`, F-21.15). Reuse across problems is not covered,
// because no response carries data for it.

import type {
  KnowledgeEdge,
  KnowledgeGraphResponse,
  KnowledgeObject,
} from "./api";
import { isVerifiedEdge, SIMILARITY } from "./knowledgeGraph";

/** Relations along which an object depends on another one. */
export const DEPENDENCY_RELATIONS: readonly KnowledgeEdge["relation"][] = [
  "DEPENDS_ON",
  "USES_THEOREM",
  "REQUIRES_ASSUMPTION",
];

/** A relation of a model or a retrieval that no checker has confirmed (UI §6.2). */
export function isHypothesis(edge: KnowledgeEdge): boolean {
  return edge.relation !== SIMILARITY && !isVerifiedEdge(edge);
}

export interface ChainStep {
  readonly object: KnowledgeObject;
  /** Edges from the selected object; the selected object itself has depth 0. */
  readonly depth: number;
  /** The edge by which the step was reached; `null` for the selected object. */
  readonly via: KnowledgeEdge | null;
}

export interface DependencyChain {
  readonly steps: readonly ChainStep[];
  /** Objects without a further dependency that are not definitions. */
  readonly openEnds: readonly KnowledgeObject[];
  /** Every edge of the chain is formally verified. */
  readonly verified: boolean;
}

const byId = (graph: KnowledgeGraphResponse) =>
  new Map(graph.objects.map((o) => [o.object_id, o]));

/**
 * Objects the selected one depends on, breadth first, down to definitions. A definition ends a
 * branch; so does an object without a further dependency, which is then listed as an open end.
 * A cycle is cut at the first repeated object.
 */
export function dependencyChain(
  graph: KnowledgeGraphResponse,
  objectId: string,
): DependencyChain | null {
  const objects = byId(graph);
  const root = objects.get(objectId);
  if (root === undefined) return null;
  const out = new Map<string, KnowledgeEdge[]>();
  for (const e of graph.edges)
    if (DEPENDENCY_RELATIONS.includes(e.relation))
      out.set(e.from_object_id, [...(out.get(e.from_object_id) ?? []), e]);
  const steps: ChainStep[] = [{ object: root, depth: 0, via: null }];
  const openEnds: KnowledgeObject[] = [];
  const seen = new Set([objectId]);
  const queue: ChainStep[] = [steps[0]!];
  while (queue.length > 0) {
    const step = queue.shift()!;
    if (step.object.object_class === "Definition") continue;
    const edges = (out.get(step.object.object_id) ?? []).filter((e) =>
      objects.has(e.to_object_id),
    );
    if (edges.length === 0 && step.depth > 0) openEnds.push(step.object);
    for (const via of edges) {
      if (seen.has(via.to_object_id)) continue;
      seen.add(via.to_object_id);
      const next = {
        object: objects.get(via.to_object_id)!,
        depth: step.depth + 1,
        via,
      };
      steps.push(next);
      queue.push(next);
    }
  }
  return {
    steps,
    openEnds,
    verified: steps.every((s) => s.via === null || isVerifiedEdge(s.via)),
  };
}

export interface Neighbour {
  readonly object: KnowledgeObject;
  readonly edge: KnowledgeEdge;
}

function neighbours(
  graph: KnowledgeGraphResponse,
  objectId: string,
  direction: "out" | "in",
  relations: readonly KnowledgeEdge["relation"][],
): Neighbour[] {
  const objects = byId(graph);
  return graph.edges.flatMap((edge) => {
    if (!relations.includes(edge.relation)) return [];
    const [self, other] =
      direction === "out"
        ? [edge.from_object_id, edge.to_object_id]
        : [edge.to_object_id, edge.from_object_id];
    const object = objects.get(other);
    return self === objectId && object !== undefined ? [{ object, edge }] : [];
  });
}

/** Theorems the selected object uses (`USES_THEOREM`), each with its edge. */
export function usedPremises(
  graph: KnowledgeGraphResponse,
  objectId: string,
): Neighbour[] {
  return neighbours(graph, objectId, "out", ["USES_THEOREM"]);
}

export interface Related {
  /** Objects the selected one specialises: it `IS_SPECIAL_CASE_OF` them or they `GENERALIZES` it. */
  readonly generalizations: readonly Neighbour[];
  /** Objects that specialise the selected one. */
  readonly specialCases: readonly Neighbour[];
  /** Proofs of the selected object (`PROVEN_BY`); several are alternative derivations. */
  readonly derivations: readonly Neighbour[];
}

export function related(
  graph: KnowledgeGraphResponse,
  objectId: string,
): Related {
  return {
    generalizations: [
      ...neighbours(graph, objectId, "out", ["IS_SPECIAL_CASE_OF"]),
      ...neighbours(graph, objectId, "in", ["GENERALIZES"]),
    ],
    specialCases: [
      ...neighbours(graph, objectId, "in", ["IS_SPECIAL_CASE_OF"]),
      ...neighbours(graph, objectId, "out", ["GENERALIZES"]),
    ],
    derivations: neighbours(graph, objectId, "out", ["PROVEN_BY"]),
  };
}

/** Relations touching the selected object that are hypotheses. */
export function hypothesesOf(
  graph: KnowledgeGraphResponse,
  objectId: string,
): KnowledgeEdge[] {
  return graph.edges.filter(
    (e) =>
      isHypothesis(e) &&
      (e.from_object_id === objectId || e.to_object_id === objectId),
  );
}

export interface GraphFilter {
  /** Only edges from this source kind; empty is every origin. Objects have no origin kind. */
  readonly origin: string;
  readonly verification: "" | "VERIFIED" | "UNVERIFIED";
  /** `yyyy-mm-dd`; empty is open. Compared with `created_at` by date, in UTC. */
  readonly from: string;
  readonly to: string;
  /** Domain of the objects (F-21.14); `NO_DOMAIN` is those without one, empty is every domain. */
  readonly domain: string;
}

/** Filter value for objects without a recorded domain; no classifier name has parentheses. */
export const NO_DOMAIN = "(none)";

export const NO_FILTER: GraphFilter = {
  origin: "",
  verification: "",
  from: "",
  to: "",
  domain: "",
};

function inPeriod(createdAt: string, filter: GraphFilter): boolean {
  const day = createdAt.slice(0, 10);
  return (
    (filter.from === "" || day >= filter.from) &&
    (filter.to === "" || day <= filter.to)
  );
}

function verificationMatches(verified: boolean, filter: GraphFilter): boolean {
  return (
    filter.verification === "" ||
    (filter.verification === "VERIFIED") === verified
  );
}

/**
 * The graph after the filters. Edges are filtered by origin, verification and period, objects by
 * verification, period and domain; an edge also needs both its objects. An object without a
 * recorded domain matches only `NO_DOMAIN`, never a domain.
 */
export function filterGraph(
  graph: KnowledgeGraphResponse,
  filter: GraphFilter,
): KnowledgeGraphResponse {
  const objects = graph.objects.filter(
    (o) =>
      verificationMatches(o.verification_status === "VERIFIED", filter) &&
      inPeriod(o.created_at, filter) &&
      (filter.domain === "" ||
        (graph.domains[o.object_id] ?? NO_DOMAIN) === filter.domain),
  );
  const kept = new Set(objects.map((o) => o.object_id));
  const edges = graph.edges.filter(
    (e) =>
      kept.has(e.from_object_id) &&
      kept.has(e.to_object_id) &&
      (filter.origin === "" || e.provenance.source.kind === filter.origin) &&
      verificationMatches(isVerifiedEdge(e), filter) &&
      inPeriod(e.created_at, filter),
  );
  return { objects, edges, domains: graph.domains };
}

/** Domains that occur on objects, for the domain filter. */
export function domainNames(graph: KnowledgeGraphResponse): string[] {
  return [
    ...new Set(graph.objects.flatMap((o) => graph.domains[o.object_id] ?? [])),
  ].sort();
}

/** Source kinds that occur on edges, for the origin filter. */
export function originKinds(graph: KnowledgeGraphResponse): string[] {
  return [...new Set(graph.edges.map((e) => e.provenance.source.kind))].sort();
}
