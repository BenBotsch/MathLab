import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { AgentExecution } from "./agents";
import { AgentActions } from "./components/AgentActions";

afterEach(cleanup);

const execution = (status: AgentExecution["status"]): AgentExecution =>
  ({
    executionId: "e1",
    agentId: "prover",
    status,
  }) as unknown as AgentExecution;

interface Sent {
  type: string;
  agent_id?: string;
  expected_state_version: number;
  parameters: Record<string, unknown>;
}

function server(reject?: string) {
  const sent: Sent[] = [];
  const fetchFn = (async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      sent.push(JSON.parse(String(init.body)) as Sent);
      return reject
        ? new Response(JSON.stringify({ type: "CONFLICT", detail: reject }), {
            status: 409,
          })
        : new Response(JSON.stringify({ state_version: 8 }), { status: 200 });
    }
    expect(url).toContain("/runs/r1");
    return new Response(JSON.stringify({ state_version: 7 }), { status: 200 });
  }) as typeof fetch;
  return { sent, fetchFn };
}

const setup = (status: AgentExecution["status"], reject?: string) => {
  const s = server(reject);
  render(
    <AgentActions
      runId="r1"
      execution={execution(status)}
      fetchFn={s.fetchFn}
    />,
  );
  return s;
};

const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("AgentActions", () => {
  it("stops only this agent after a confirmation", async () => {
    const { sent } = setup("RUNNING");
    fireEvent.click(screen.getByRole("button", { name: "Agent stoppen" }));
    expect(screen.getByRole("alertdialog").textContent).toContain(
      "der Run läuft weiter",
    );
    expect(sent).toEqual([]);
    fireEvent.click(
      screen.getAllByRole("button", { name: "Agent stoppen" }).at(-1)!,
    );
    await screen.findByText("Stopp angefordert.");
    expect(sent).toEqual([
      expect.objectContaining({
        type: "agent.stop",
        agent_id: "prover",
        expected_state_version: 7,
        parameters: { execution_id: "e1", confirm: true },
      }),
    ]);
  });

  it("cancelling the confirmation sends nothing", () => {
    const { sent } = setup("RUNNING");
    fireEvent.click(screen.getByRole("button", { name: "Agent stoppen" }));
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(sent).toEqual([]);
  });

  it("an ended execution cannot be stopped but can be retried", async () => {
    const { sent } = setup("FAILED");
    expect(
      (
        screen.getByRole("button", {
          name: "Agent stoppen",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));
    type("Geänderter Kontext", "use the lemma");
    type("Zeitbudget (s)", "30");
    fireEvent.click(screen.getByRole("button", { name: "Senden" }));
    await screen.findByText("Neue Ausführung angefordert.");
    expect(sent[0]).toMatchObject({
      type: "agent.follow_up",
      parameters: {
        execution_id: "e1",
        instruction: "use the lemma",
        max_runtime_seconds: 30,
      },
    });
  });

  it("retry is offered only for failed or cancelled executions", () => {
    setup("RUNNING");
    expect(
      screen.queryByRole("button", { name: "Erneut versuchen" }),
    ).toBeNull();
  });

  it("sends a new attempt with model, strategy and budget", async () => {
    const { sent } = setup("RUNNING");
    fireEvent.click(screen.getByRole("button", { name: "Neuer Versuch" }));
    type("Modellprofil", "small_model");
    type("Strategie", "induction");
    fireEvent.click(screen.getByRole("button", { name: "Senden" }));
    await screen.findByText("Neue Ausführung angefordert.");
    expect(sent[0]?.parameters).toEqual({
      execution_id: "e1",
      model_profile: "small_model",
      strategy: "induction",
    });
  });

  it("sends a follow-up instruction and a hint", async () => {
    const { sent } = setup("PAUSED");
    fireEvent.click(screen.getByRole("button", { name: "Folgeanweisung" }));
    type("Anweisung", "try n = 0 first");
    fireEvent.click(screen.getByRole("button", { name: "Senden" }));
    await screen.findByText("Neue Ausführung angefordert.");
    fireEvent.click(screen.getByRole("button", { name: "Hinweis" }));
    type("Hinweistext", "the sum telescopes");
    fireEvent.click(screen.getByRole("button", { name: "Senden" }));
    await screen.findByText("Hinweis gespeichert.");
    expect(sent.map((s) => [s.type, s.agent_id, s.parameters])).toEqual([
      [
        "agent.follow_up",
        "prover",
        { execution_id: "e1", instruction: "try n = 0 first" },
      ],
      ["hint.add", "prover", { text: "the sum telescopes" }],
    ]);
  });

  it("incomplete forms are not sent", () => {
    const { sent } = setup("RUNNING");
    fireEvent.click(screen.getByRole("button", { name: "Neuer Versuch" }));
    fireEvent.click(screen.getByRole("button", { name: "Senden" }));
    expect(screen.getByRole("alert").textContent).toBe(
      "Mindestens eine Änderung angeben.",
    );
    type("Zeitbudget (s)", "-1");
    fireEvent.click(screen.getByRole("button", { name: "Senden" }));
    expect(screen.getByRole("alert").textContent).toContain("positive Zahl");
    expect(sent).toEqual([]);
  });

  it("shows the server's rejection", async () => {
    setup("RUNNING", "agent execution e1 is not active");
    fireEvent.click(screen.getByRole("button", { name: "Folgeanweisung" }));
    type("Anweisung", "x");
    fireEvent.click(screen.getByRole("button", { name: "Senden" }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect(screen.queryByText("Neue Ausführung angefordert.")).toBeNull();
  });
});
