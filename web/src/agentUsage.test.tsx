import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { agentUsage } from "./agentUsage";
import type { EventEnvelope } from "./api";
import { AgentUsageTable } from "./components/AgentUsageTable";
import fixture from "./fixtures/agent-usage.json";

const events = fixture.events as unknown as EventEnvelope[];

afterEach(cleanup);

describe("agentUsage", () => {
  it("sums per agent exactly as the server run metrics", () => {
    const sums = Object.fromEntries(
      agentUsage(events).map((r) => [r.agentId, r.usage]),
    );
    expect(sums).toEqual(fixture.usage_by_agent);
  });

  it("pairs tool calls with latency, status, model and retries", () => {
    const prover = agentUsage(events).find((r) => r.agentId === "prover")!;
    expect(
      prover.toolCalls.map((c) => [
        c.tool,
        c.model,
        c.latencyMs,
        c.status,
        c.tokens,
        c.retry,
      ]),
    ).toEqual([
      ["lean_check", "local-llm-32b", 2250, "FAILED", null, false],
      ["lean_check", "local-llm-32b", 800, "OK", 40, true],
    ]);
    expect(prover.retries).toBe(1);
    const planner = agentUsage(events).find((r) => r.agentId === "planner")!;
    expect(planner.toolCalls[0]).toMatchObject({
      status: "OPEN",
      latencyMs: null,
    });
  });
});

describe("AgentUsageTable", () => {
  it("shows sums, missing values as not recorded and the tool calls", () => {
    render(<AgentUsageTable events={events} />);
    const prover = screen.getByRole("region", { name: "Verbrauch prover" });
    expect(within(prover).getByText("1320")).toBeTruthy();
    expect(within(prover).getByText("0.75")).toBeTruthy();
    expect(within(prover).getByText("2250 ms")).toBeTruthy();
    expect(within(prover).getByText(/\(Retry\)/)).toBeTruthy();
    const planner = screen.getByRole("region", { name: "Verbrauch planner" });
    expect(within(planner).getByText(/1 ohne Tokenangabe/)).toBeTruthy();
    expect(
      within(planner).getAllByText(/nicht erfasst/).length,
    ).toBeGreaterThan(0);
  });
});
