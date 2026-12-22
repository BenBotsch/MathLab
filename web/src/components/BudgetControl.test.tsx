import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { RunDetail, RunLimits } from "../api";
import { RunHeader } from "./RunHeader";
import { metricsView, runMetrics } from "../apiFixtures";

const LIMITS: RunLimits = {
  model_calls: 40,
  tokens: null,
  runtime_seconds: 600,
};

const detail = (
  limits: RunLimits = LIMITS,
  over: Partial<RunDetail> = {},
): RunDetail => ({
  run_id: "r1",
  status: "RUNNING",
  last_sequence: 9,
  pause_reason: null,
  state_version: 3,
  metrics: metricsView({ model_calls_used: 10, runtime_seconds_used: 100 }),
  run_metrics: runMetrics({
    agents_active: 1,
    agents_completed: 0,
    proof_attempts: 0,
    search_branches: 0,
    verified_lemmas: 0,
    verified_proofs: 0,
    open_obligations: 0,
    tokens_used: 0,
    attempts_without_token_count: 0,
  }),
  created: null,
  limits,
  remaining: {
    model_calls: limits.model_calls - 10,
    tokens: null,
    runtime_seconds: limits.runtime_seconds - 100,
  },
  ...over,
});

const ok = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200 });

/** Fake backend: answers commands with `answer` and serves `current` limits afterwards. */
function backend(answer: () => Promise<Response> | Response, after: RunLimits) {
  const bodies: Record<string, unknown>[] = [];
  let accepted = false;
  const fetchFn: typeof fetch = async (input, init) => {
    if (String(input).endsWith("/commands")) {
      bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
      const response = await answer();
      accepted = response.ok;
      return response;
    }
    return ok(detail(accepted ? after : LIMITS));
  };
  return { fetchFn, bodies };
}

function field(name: string) {
  return screen.getByRole("spinbutton", { name });
}

afterEach(cleanup);

describe("budget change in the run header", () => {
  it("shows the new limit only after the backend acknowledges", async () => {
    let release: (r: Response) => void = () => undefined;
    const { fetchFn, bodies } = backend(
      () => new Promise<Response>((resolve) => (release = resolve)),
      { ...LIMITS, model_calls: 60 },
    );
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    expect(
      await screen.findByText("40 Modellaufrufe, 10 min 0 s"),
    ).toBeTruthy();

    fireEvent.change(field("Modellaufrufe"), { target: { value: "60" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Begründung" }), {
      target: { value: "more search" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Budget ändern" }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({
      type: "run.budget",
      expected_state_version: 3,
      parameters: { limits: { max_model_calls: 60 }, reason: "more search" },
    });
    expect(screen.getByText("40 Modellaufrufe, 10 min 0 s")).toBeTruthy();

    release(ok({ run_status: "RUNNING", state_version: 4 }));
    expect(
      await screen.findByText("60 Modellaufrufe, 10 min 0 s"),
    ).toBeTruthy();
  });

  it("sends a large increase only after confirmation", async () => {
    const { fetchFn, bodies } = backend(
      () => ok({ run_status: "RUNNING", state_version: 4 }),
      { ...LIMITS, runtime_seconds: 1200 },
    );
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.change(
      await screen.findByRole("spinbutton", { name: "Laufzeit (s)" }),
      {
        target: { value: "1200" },
      },
    );
    fireEvent.click(screen.getByRole("button", { name: "Budget ändern" }));
    expect(screen.getByRole("alertdialog").textContent).toContain(
      "Budget wirklich von 600 auf 1200 erhöhen?",
    );
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(bodies).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Budget ändern" }));
    fireEvent.click(screen.getByRole("button", { name: "Budget erhöhen" }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({
      parameters: { limits: { max_runtime_seconds: 1200 } },
    });
    expect(
      await screen.findByText("40 Modellaufrufe, 20 min 0 s"),
    ).toBeTruthy();
  });

  it("sends a small change or a decrease without asking", async () => {
    const { fetchFn, bodies } = backend(
      () => ok({ run_status: "RUNNING", state_version: 4 }),
      { ...LIMITS, model_calls: 20 },
    );
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.change(
      await screen.findByRole("spinbutton", { name: "Modellaufrufe" }),
      {
        target: { value: "20" },
      },
    );
    fireEvent.click(screen.getByRole("button", { name: "Budget ändern" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({
      parameters: { limits: { max_model_calls: 20 } },
    });
  });

  it("shows the reason of a change above the quota and keeps the limit", async () => {
    const message = "max_model_calls 101 exceeds the quota of 100";
    const { fetchFn } = backend(
      () =>
        new Response(JSON.stringify({ error: "VALIDATION_ERROR", message }), {
          status: 422,
        }),
      { ...LIMITS, model_calls: 101 },
    );
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    fireEvent.change(
      await screen.findByRole("spinbutton", { name: "Modellaufrufe" }),
      {
        target: { value: "70" },
      },
    );
    fireEvent.click(screen.getByRole("button", { name: "Budget ändern" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      `Eingabe abgelehnt: ${message}`,
    );
    expect(screen.getByText("40 Modellaufrufe, 10 min 0 s")).toBeTruthy();
  });

  it("refuses input that is no whole number and unchanged values", async () => {
    const { fetchFn, bodies } = backend(() => ok({}), LIMITS);
    render(<RunHeader runId="r1" fetchFn={fetchFn} />);
    const submit = await screen.findByRole("button", { name: "Budget ändern" });
    expect(submit).toHaveProperty("disabled", true);
    fireEvent.change(field("Modellaufrufe"), { target: { value: "40" } });
    expect(submit).toHaveProperty("disabled", true);
    fireEvent.change(field("Modellaufrufe"), { target: { value: "1.5" } });
    expect(submit).toHaveProperty("disabled", true);
    expect(screen.getByRole("status").textContent).toBe(
      "Nur ganze Zahlen ab 0.",
    );
    fireEvent.click(submit);
    expect(bodies).toEqual([]);
  });

  it("is locked in replay and for a finished run", async () => {
    const { fetchFn, bodies } = backend(() => ok({}), LIMITS);
    render(<RunHeader runId="r1" fetchFn={fetchFn} replayAt={5} />);
    expect(
      await screen.findByRole("spinbutton", { name: "Modellaufrufe" }),
    ).toHaveProperty("disabled", true);
    cleanup();
    render(
      <RunHeader
        runId="r1"
        fetchFn={async () => ok(detail(LIMITS, { status: "COMPLETED" }))}
      />,
    );
    expect(
      await screen.findByRole("spinbutton", { name: "Modellaufrufe" }),
    ).toHaveProperty("disabled", true);
    expect(bodies).toEqual([]);
  });
});
