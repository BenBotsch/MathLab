import { agentUsage, type ToolCallRow } from "../agentUsage";
import type { EventEnvelope } from "../api";

const NOT_RECORDED = "nicht erfasst";

const STATUS_LABEL: Record<ToolCallRow["status"], string> = {
  OPEN: "Läuft",
  OK: "Abgeschlossen",
  FAILED: "Fehlgeschlagen",
};

const opt = (v: number | null, unit = "") =>
  v === null ? NOT_RECORDED : `${v}${unit}`;

/**
 * Tool calls per agent with model, latency, result status and retries, and the usage sums per
 * agent of the run metrics (UI §12.1; F-18.04). Cost is per agent; the events record none per
 * tool call.
 */
export function AgentUsageTable({
  events,
}: {
  events: readonly EventEnvelope[];
}) {
  const rows = agentUsage(events);
  if (rows.length === 0) return null;
  return (
    <section className="agent-usage" aria-label="Toolaufrufe und Kosten">
      <h4>Toolaufrufe, Latenzen und Kosten</h4>
      {rows.map(({ agentId, usage, toolCalls, retries }) => (
        <section key={agentId} aria-label={`Verbrauch ${agentId}`}>
          <h5>{agentId}</h5>
          <dl>
            <dt>Modellaufrufe</dt>
            <dd>
              {usage.calls}
              {usage.calls_without_token_count > 0 &&
                ` (${usage.calls_without_token_count} ohne Tokenangabe)`}
            </dd>
            <dt>Tokens</dt>
            <dd>{usage.tokens}</dd>
            <dt>Kosten</dt>
            <dd>{opt(usage.cost)}</dd>
            <dt>CPU / GPU</dt>
            <dd>
              {opt(usage.cpu_seconds, " s")} / {opt(usage.gpu_seconds, " s")}
            </dd>
            <dt>Retries</dt>
            <dd>{retries}</dd>
          </dl>
          {toolCalls.length > 0 && (
            <table className="agent-usage-calls">
              <thead>
                <tr>
                  <th scope="col">Tool</th>
                  <th scope="col">Modell</th>
                  <th scope="col">Latenz</th>
                  <th scope="col">Status</th>
                  <th scope="col">Tokens</th>
                </tr>
              </thead>
              <tbody>
                {toolCalls.map((c) => (
                  <tr key={c.callId} data-status={c.status}>
                    <td>
                      <code>{c.tool}</code>
                      {c.retry && " (Retry)"}
                    </td>
                    <td>{c.model ?? NOT_RECORDED}</td>
                    <td>{opt(c.latencyMs, " ms")}</td>
                    <td>{STATUS_LABEL[c.status]}</td>
                    <td>{opt(c.tokens)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      ))}
    </section>
  );
}
