import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow } from "@xyflow/react";
import { useEffect, useMemo, useState } from "react";
import {
  ApiRequestError,
  getKnowledgeGraph,
  type KnowledgeGraphResponse,
  type KnowledgeObject,
} from "../api";
import {
  dependencyChain,
  filterGraph,
  NO_FILTER,
  type GraphFilter,
} from "../knowledgeExplore";
import { toKnowledgeFlow } from "../knowledgeGraph";
import { KnowledgeExplorer, KnowledgeFilterBar } from "./KnowledgeExplorer";

type Load =
  | { kind: "loading" }
  | { kind: "loaded"; graph: KnowledgeGraphResponse }
  | { kind: "failed"; message: string };

/**
 * Knowledge graph view (UI §6, F-21.01): objects and typed relations from GET /knowledge-graph.
 * The selection is the shell's node selection, because a lemma keeps the ID of its proof node
 * (F-10.03). That makes the lemma findable both ways: a node selected in the proof graph is
 * marked here, and `onOpenInProofGraph` leads from a lemma back to its run and node.
 */
export function KnowledgeGraph({
  fetchFn,
  selectedId,
  onSelect,
  onOpenInProofGraph,
}: {
  fetchFn: typeof fetch;
  selectedId: string | null;
  onSelect: (objectId: string) => void;
  onOpenInProofGraph: (object: KnowledgeObject) => void;
}) {
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [filter, setFilter] = useState<GraphFilter>(NO_FILTER);

  useEffect(() => {
    let active = true;
    getKnowledgeGraph(fetchFn).then(
      (graph) => active && setLoad({ kind: "loaded", graph }),
      (err: unknown) => {
        const message =
          err instanceof ApiRequestError
            ? `${err.error}: ${err.message}`
            : "Backend nicht erreichbar";
        if (active) setLoad({ kind: "failed", message });
      },
    );
    return () => {
      active = false;
    };
  }, [fetchFn]);

  const shown = useMemo(
    () => (load.kind === "loaded" ? filterGraph(load.graph, filter) : null),
    [load, filter],
  );
  const flow = useMemo(() => {
    if (shown === null) return null;
    const chain =
      selectedId === null ? null : dependencyChain(shown, selectedId);
    const marked = new Set(
      (chain?.steps ?? []).slice(1).map((s) => s.object.object_id),
    );
    return toKnowledgeFlow(shown, selectedId, marked);
  }, [shown, selectedId]);

  if (load.kind === "loading") return <p>Lade Wissensgraph …</p>;
  if (load.kind === "failed") return <p role="alert">{load.message}</p>;
  const full = load.graph;
  const graph = shown ?? full;
  const selected = full.objects.find((o) => o.object_id === selectedId);

  return (
    <section className="knowledge-graph" aria-label="Wissensgraph">
      <h2>Knowledge Graph</h2>
      {full.objects.length > 0 && (
        <KnowledgeFilterBar graph={full} filter={filter} onChange={setFilter} />
      )}
      {full.objects.length === 0 ? (
        <p>Der Wissensgraph ist leer.</p>
      ) : graph.objects.length === 0 ? (
        <p>Keine Objekte für diese Filter.</p>
      ) : (
        <div className="knowledge-canvas">
          <ReactFlow
            nodes={flow?.nodes ?? []}
            edges={flow?.edges ?? []}
            onNodeClick={(_, node) => onSelect(node.id)}
            nodesConnectable={false}
            fitView
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>
      )}
      <p className="placeholder">
        Durchgezogene Kanten sind formal verifiziert. Gestrichelte Kanten tragen
        ihre Erkenntnisstufe als Beschriftung; Ähnlichkeit ist keine formale
        Beziehung.
      </p>
      {selectedId !== null && selected === undefined && (
        <p data-testid="knowledge-missing">
          Der ausgewählte Knoten ist nicht im Wissensgraphen.
        </p>
      )}
      {selected && (
        <div className="knowledge-detail" data-testid="knowledge-detail">
          <h3>
            {selected.object_class}: {selected.name}
          </h3>
          <p>
            {selected.verification_status === "VERIFIED"
              ? "Formal verifiziert"
              : "Nicht verifiziert"}
            {" · Fachgebiet: "}
            {full.domains[selected.object_id] ?? "nicht erfasst"}
            {selected.proof_artifact_id && (
              <>
                {" "}
                · Nachweis <code>{selected.proof_artifact_id}</code>
              </>
            )}
          </p>
          <button type="button" onClick={() => onOpenInProofGraph(selected)}>
            Im Proof Graph öffnen
          </button>
          <KnowledgeExplorer
            graph={graph}
            complete={full}
            object={selected}
            fetchFn={fetchFn}
            onSelect={onSelect}
          />
        </div>
      )}
      <ul className="knowledge-list" aria-label="Wissensobjekte">
        {graph.objects.map((o) => (
          <li key={o.object_id}>
            <button
              type="button"
              aria-pressed={o.object_id === selectedId}
              onClick={() => onSelect(o.object_id)}
            >
              {o.object_class}: {o.name}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
