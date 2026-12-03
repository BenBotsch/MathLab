import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow } from "@xyflow/react";
import { useEffect, useMemo, useState } from "react";
import {
  ApiRequestError,
  getKnowledgeGraph,
  type KnowledgeGraphResponse,
  type KnowledgeObject,
} from "../api";
import { toKnowledgeFlow } from "../knowledgeGraph";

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

  const flow = useMemo(
    () =>
      load.kind === "loaded" ? toKnowledgeFlow(load.graph, selectedId) : null,
    [load, selectedId],
  );

  if (load.kind === "loading") return <p>Lade Wissensgraph …</p>;
  if (load.kind === "failed") return <p role="alert">{load.message}</p>;
  const { graph } = load;
  const selected = graph.objects.find((o) => o.object_id === selectedId);

  return (
    <section className="knowledge-graph" aria-label="Wissensgraph">
      <h2>Knowledge Graph</h2>
      {graph.objects.length === 0 ? (
        <p>Der Wissensgraph ist leer.</p>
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
