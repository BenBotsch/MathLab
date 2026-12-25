import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow } from "@xyflow/react";
import { useMemo, useState } from "react";
import { getKnowledgeGraph, type KnowledgeObject } from "../api";
import {
  dependencyChain,
  filterGraph,
  NO_FILTER,
  type GraphFilter,
} from "../knowledgeExplore";
import { toKnowledgeFlow } from "../knowledgeGraph";
import { KnowledgeExplorer, KnowledgeFilterBar } from "./KnowledgeExplorer";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { VERIFICATION_STATUS_LABEL } from "../statusLabels";
import { Button } from "./ui/Button";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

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
  const { data, error, reload } = useLoad(getKnowledgeGraph, fetchFn, "");
  const [filter, setFilter] = useState<GraphFilter>(NO_FILTER);

  const shown = useMemo(
    () => (data === undefined ? null : filterGraph(data, filter)),
    [data, filter],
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

  if (error !== undefined)
    return <ErrorState onRetry={reload}>{errorText(error)}</ErrorState>;
  if (data === undefined) return <p>Lade Wissensgraph …</p>;
  const full = data;
  const graph = shown ?? full;
  const selected = full.objects.find((o) => o.object_id === selectedId);

  return (
    <Panel
      className="knowledge-graph"
      label="Wissensgraph"
      title="Knowledge Graph"
      level={2}
    >
      {full.objects.length > 0 && (
        <KnowledgeFilterBar graph={full} filter={filter} onChange={setFilter} />
      )}
      {full.objects.length === 0 ? (
        <EmptyState>Der Wissensgraph ist leer.</EmptyState>
      ) : graph.objects.length === 0 ? (
        <EmptyState>Keine Objekte für diese Filter.</EmptyState>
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
            {VERIFICATION_STATUS_LABEL[selected.verification_status]}
            {" · Fachgebiet: "}
            {full.domains[selected.object_id] ?? "nicht erfasst"}
            {selected.proof_artifact_id && (
              <>
                {" "}
                · Nachweis <code>{selected.proof_artifact_id}</code>
              </>
            )}
          </p>
          <Button onClick={() => onOpenInProofGraph(selected)}>
            Im Proof Graph öffnen
          </Button>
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
            <Button
              aria-pressed={o.object_id === selectedId}
              onClick={() => onSelect(o.object_id)}
            >
              {o.object_class}: {o.name}
            </Button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
