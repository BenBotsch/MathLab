import type { AttemptInfo } from "../../attempt";
import { EmptyState } from "../ui/EmptyState";
import { Panel } from "../ui/Panel";
import { NOT_RECORDED } from "./notRecorded";

function value(v: number | string | null, unit = ""): string {
  return v === null ? NOT_RECORDED : `${v}${unit}`;
}

/** Agent, versions, resources and retries of the node's attempt (UI §7.1 points 7 and 8; F-17.06). */
export function AttemptView({ info }: { info: AttemptInfo | null }) {
  if (info === null)
    return (
      <Panel label="Versionen und Ressourcen" level={4}>
        <EmptyState>
          Zu diesem Knoten ist kein Beweisversuch erfasst.
        </EmptyState>
      </Panel>
    );
  const f = info.finished;
  return (
    <Panel label="Versionen und Ressourcen" level={4}>
      <dl>
        <dt>Versuch</dt>
        <dd>
          <code>{info.attemptId}</code>
        </dd>
        <dt>Agent</dt>
        <dd>
          {value(info.agentId)}
          {info.agentVersion && ` · v${info.agentVersion}`}
          {info.strategyId && ` · Strategie ${info.strategyId}`}
        </dd>
        <dt>Modell</dt>
        <dd>
          {value(info.model)}
          {info.modelVersion && ` · ${info.modelVersion}`}
          {info.promptVersion && ` · Prompt ${info.promptVersion}`}
        </dd>
        <dt>Toolversionen</dt>
        <dd>
          {info.tools.length === 0
            ? NOT_RECORDED
            : info.tools.map(([n, v]) => `${n} ${v ?? "unbekannt"}`).join(", ")}
        </dd>
        {f === null ? (
          <>
            <dt>Ressourcen</dt>
            <dd>Versuch läuft noch, kein Verbrauch erfasst.</dd>
          </>
        ) : (
          <>
            <dt>Dauer</dt>
            <dd>{value(f.durationMs, " ms")}</dd>
            <dt>Modellaufrufe</dt>
            <dd>{value(f.modelCalls)}</dd>
            <dt>Tokens ein/aus</dt>
            <dd>
              {value(f.inputTokens)} / {value(f.outputTokens)}
            </dd>
            <dt>Speicherhöchststand</dt>
            <dd>{value(f.peakMemoryBytes, " Byte")}</dd>
            <dt>Lokale Retries</dt>
            <dd>{value(f.retries)}</dd>
            <dt>Stoppgrund</dt>
            <dd>{value(f.stopReason)}</dd>
          </>
        )}
      </dl>
    </Panel>
  );
}
