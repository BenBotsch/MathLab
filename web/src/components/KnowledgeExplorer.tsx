import type { KnowledgeGraphResponse, KnowledgeObject } from "../api";
import {
  dependencyChain,
  domainNames,
  hypothesesOf,
  NO_DOMAIN,
  related,
  usedPremises,
  type GraphFilter,
  type Neighbour,
  originKinds,
} from "../knowledgeExplore";
import { edgeLook, isVerifiedEdge } from "../knowledgeGraph";
import { ObjectReuse } from "./ObjectReuse";
import { PossiblePremises } from "./PossiblePremises";

const label = (o: KnowledgeObject) => `${o.object_class}: ${o.name}`;

function NeighbourList({
  title,
  items,
  empty,
  onSelect,
}: {
  title: string;
  items: readonly Neighbour[];
  empty: string;
  onSelect: (id: string) => void;
}) {
  return (
    <section aria-label={title}>
      <h4>{title}</h4>
      {items.length === 0 ? (
        <p>{empty}</p>
      ) : (
        <ul>
          {items.map(({ object, edge }) => (
            <li key={edge.edge_id}>
              <button type="button" onClick={() => onSelect(object.object_id)}>
                {label(object)}
              </button>{" "}
              <span>
                {isVerifiedEdge(edge) ? "verifiziert" : edgeLook(edge).label}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Filter form of UI §6.3: domain, origin, verification and period. */
export function KnowledgeFilterBar({
  graph,
  filter,
  onChange,
}: {
  graph: KnowledgeGraphResponse;
  filter: GraphFilter;
  onChange: (filter: GraphFilter) => void;
}) {
  const set = <K extends keyof GraphFilter>(key: K, value: GraphFilter[K]) =>
    onChange({ ...filter, [key]: value });
  return (
    <form
      className="timeline-filter"
      aria-label="Wissensgraph filtern"
      onSubmit={(e) => e.preventDefault()}
    >
      <label>
        Fachgebiet
        <select
          value={filter.domain}
          onChange={(e) => set("domain", e.target.value)}
        >
          <option value="">Alle</option>
          {domainNames(graph).map((domain) => (
            <option key={domain} value={domain}>
              {domain}
            </option>
          ))}
          <option value={NO_DOMAIN}>Nicht erfasst</option>
        </select>
      </label>
      <label>
        Herkunft der Beziehung
        <select
          value={filter.origin}
          onChange={(e) => set("origin", e.target.value)}
        >
          <option value="">Alle</option>
          {originKinds(graph).map((kind) => (
            <option key={kind} value={kind}>
              {kind}
            </option>
          ))}
        </select>
      </label>
      <label>
        Verifikation
        <select
          value={filter.verification}
          onChange={(e) =>
            set("verification", e.target.value as GraphFilter["verification"])
          }
        >
          <option value="">Alle</option>
          <option value="VERIFIED">Verifiziert</option>
          <option value="UNVERIFIED">Nicht verifiziert</option>
        </select>
      </label>
      <label>
        Von
        <input
          type="date"
          value={filter.from}
          onChange={(e) => set("from", e.target.value)}
        />
      </label>
      <label>
        Bis
        <input
          type="date"
          value={filter.to}
          onChange={(e) => set("to", e.target.value)}
        />
      </label>
    </form>
  );
}

/**
 * What the graph says about the selected object (UI §6.3; F-21.02): its dependency chain down to
 * definitions, the theorems it uses, generalisations, special cases and alternative derivations,
 * and the relations that are only hypotheses. Possible premises are loaded separately and shown
 * apart from the used theorems (F-21.15). For a lemma or theorem, the other problems whose
 * verified steps use it are loaded separately too (F-21.16); the graph filter does not apply to
 * them. `graph` may be filtered; `complete` is the unfiltered graph, so that a used theorem
 * hidden by a filter is not offered as a possible premise.
 */
export function KnowledgeExplorer({
  graph,
  complete,
  object,
  onSelect,
  fetchFn,
}: {
  graph: KnowledgeGraphResponse;
  complete: KnowledgeGraphResponse;
  object: KnowledgeObject;
  onSelect: (id: string) => void;
  fetchFn?: typeof fetch;
}) {
  const used = usedPremises(graph, object.object_id);
  const chain = dependencyChain(graph, object.object_id);
  const rel = related(graph, object.object_id);
  const hypotheses = hypothesesOf(graph, object.object_id);
  const names = new Map(graph.objects.map((o) => [o.object_id, o]));
  return (
    <div className="knowledge-explorer">
      <section aria-label="Abhängigkeitskette">
        <h4>Abhängigkeitskette</h4>
        {chain === null || chain.steps.length <= 1 ? (
          <p>Keine Abhängigkeiten erfasst.</p>
        ) : (
          <>
            <ol>
              {chain.steps.slice(1).map(({ object: o, depth, via }) => (
                <li key={o.object_id} data-depth={depth}>
                  <button type="button" onClick={() => onSelect(o.object_id)}>
                    {label(o)}
                  </button>{" "}
                  (Tiefe {depth}
                  {via !== null && !isVerifiedEdge(via)
                    ? ", Beziehung nicht verifiziert"
                    : ""}
                  )
                </li>
              ))}
            </ol>
            <p>
              {chain.openEnds.length === 0
                ? "Alle Zweige enden bei Definitionen."
                : `Ohne Definition am Ende: ${chain.openEnds.map(label).join(", ")}.`}{" "}
              {chain.verified
                ? "Alle Beziehungen der Kette sind formal verifiziert."
                : "Mindestens eine Beziehung der Kette ist nicht verifiziert."}
            </p>
          </>
        )}
      </section>
      <NeighbourList
        title="Verwendete Theoreme"
        items={used}
        empty="Keine verwendeten Theoreme erfasst."
        onSelect={onSelect}
      />
      <PossiblePremises
        key={object.object_id}
        objectId={object.object_id}
        usedNames={usedPremises(complete, object.object_id).map(
          (n) => n.object.name,
        )}
        fetchFn={fetchFn}
      />
      {(object.object_class === "Lemma" ||
        object.object_class === "Theorem") && (
        <ObjectReuse
          key={`reuse-${object.object_id}`}
          objectId={object.object_id}
          fetchFn={fetchFn}
        />
      )}
      <NeighbourList
        title="Verallgemeinerungen"
        items={rel.generalizations}
        empty="Keine Verallgemeinerung erfasst."
        onSelect={onSelect}
      />
      <NeighbourList
        title="Spezialfälle"
        items={rel.specialCases}
        empty="Kein Spezialfall erfasst."
        onSelect={onSelect}
      />
      <NeighbourList
        title="Herleitungen"
        items={rel.derivations}
        empty="Keine Herleitung erfasst."
        onSelect={onSelect}
      />
      <section aria-label="Hypothesen">
        <h4>Hypothesen</h4>
        {hypotheses.length === 0 ? (
          <p>Keine unverifizierten Beziehungen.</p>
        ) : (
          <ul>
            {hypotheses.map((e) => (
              <li key={e.edge_id}>
                Hypothese:{" "}
                {names.get(e.from_object_id)?.name ?? e.from_object_id}{" "}
                {e.relation} {names.get(e.to_object_id)?.name ?? e.to_object_id}{" "}
                ({e.provenance.epistemic_level}, nicht verifiziert)
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
