import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventEnvelope } from "./api";
import { ProblemExplorer } from "./components/ProblemExplorer";
import { foldProblems, PROBLEM_STREAM_ID } from "./problems";

const LEAN = "theorem t : True";

/** A backend with one imported problem; a review appends its events to the register. */
function backend(
  format = "LEAN",
  startError: string | null = null,
  refusal: { review?: string; original?: number } = {},
) {
  const events: EventEnvelope[] = [];
  const append = (type: string, payload: Record<string, unknown>) =>
    events.push({
      event_id: `e${events.length + 1}`,
      sequence: events.length + 1,
      timestamp: "2026-12-22T12:00:00Z",
      type,
      schema_version: 1,
      run_id: PROBLEM_STREAM_ID,
      trace_id: "t",
      payload,
    });
  append("problem.created", {
    problem_id: "p1",
    title: "Trivial",
    input_format: format,
    original: `sha256:${"a".repeat(64)}`,
    informal_statement: "Wahr ist wahr.",
  });
  const posts: { path: string; body: Record<string, unknown> }[] = [];
  const json = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), { status });
  const fetchFn: typeof fetch = async (input, init) => {
    const url = new URL(String(input), "http://x");
    const path = url.pathname.replace("/api/v1", "");
    if (init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as Record<string, unknown>;
      posts.push({ path, body });
      if (path.endsWith("/fidelity-reviews")) {
        if (refusal.review !== undefined)
          return json(
            { error: "PERMISSION_DENIED", message: refusal.review },
            403,
          );
        const approved = Object.values(body.checklist as object).every(Boolean);
        append("problem.formalized", {
          problem_id: "p1",
          formal_statement_id: "f1",
          statement_hash: "sha256:h",
        });
        append("statement.fidelity.reviewed", {
          formal_statement_id: "f1",
          approved,
        });
        return json({ approved }, 201);
      }
      return startError === null
        ? json({ run_id: "r-new" }, 202)
        : json({ error: "CONFLICT", message: startError }, 409);
    }
    if (path === "/runs") return json({ runs: [] });
    if (path.endsWith("/events")) {
      const after = Number(url.searchParams.get("after"));
      return json(events.filter((e) => e.sequence > after));
    }
    return new Response(LEAN, { status: refusal.original ?? 200 });
  };
  return { fetchFn, posts };
}

async function open(fetchFn: typeof fetch, onRunStarted = vi.fn()) {
  render(<ProblemExplorer fetchFn={fetchFn} onRunStarted={onRunStarted} />);
  fireEvent.click(await screen.findByRole("button", { name: "Trivial" }));
}

async function approve() {
  await screen.findAllByText(LEAN);
  const form = screen.getByRole("form", { name: "Zielaussage prüfen" });
  for (const box of within(form).getAllByRole("checkbox")) fireEvent.click(box);
  fireEvent.click(
    within(form).getByRole("button", { name: "Zielaussage bestätigen" }),
  );
  return screen.findByRole("form", { name: "Run starten" });
}

afterEach(cleanup);

describe("start a run from a problem (F-15.24)", () => {
  it("offers the start only after a person approved the statement", async () => {
    const { fetchFn, posts } = backend();
    await open(fetchFn);
    expect(screen.queryByRole("form", { name: "Run starten" })).toBeNull();
    const form = screen.getByRole("form", { name: "Zielaussage prüfen" });
    expect(form.textContent).toContain("Wahr ist wahr.");
    expect(within(form).getAllByRole("checkbox")).toHaveLength(7);
    await approve();
    expect(screen.queryByText(/Noch keine bestätigte/)).toBeNull();
    expect(Object.values(posts[0]!.body.checklist as object)).toEqual(
      Array(7).fill(true),
    );
  });

  it("rejects with notes and offers no start", async () => {
    const { fetchFn, posts } = backend();
    await open(fetchFn);
    await screen.findAllByText(LEAN);
    const form = screen.getByRole("form", { name: "Zielaussage prüfen" });
    fireEvent.change(within(form).getByLabelText("Anmerkungen"), {
      target: { value: "Voraussetzung fehlt" },
    });
    fireEvent.click(
      within(form).getByRole("button", { name: "Zielaussage ablehnen" }),
    );
    expect(await screen.findByText("Zielaussage abgelehnt.")).toBeDefined();
    expect(posts[0]!.body.notes).toBe("Voraussetzung fehlt");
    expect(screen.queryByRole("form", { name: "Run starten" })).toBeNull();
  });

  it("sends mode and budget and reports the new run", async () => {
    const { fetchFn, posts } = backend();
    const started = vi.fn();
    await open(fetchFn, started);
    const form = await approve();
    fireEvent.change(within(form).getByLabelText("Modellaufrufe"), {
      target: { value: "7" },
    });
    fireEvent.change(within(form).getByLabelText("Laufzeit in Sekunden"), {
      target: { value: "60" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Run starten" }));
    await vi.waitFor(() => expect(started).toHaveBeenCalledWith("r-new"));
    expect(posts[1]).toEqual({
      path: "/runs",
      body: {
        problem_id: "p1",
        proposals_only: false,
        model_calls: 7,
        runtime_seconds: 60,
        max_tokens: null,
        studies: [],
      },
    });
  });

  it("shows why a start was refused", async () => {
    const { fetchFn } = backend("LEAN", "user quota exceeded");
    const started = vi.fn();
    await open(fetchFn, started);
    const form = await approve();
    fireEvent.change(within(form).getByLabelText("Modus"), {
      target: { value: "proposals" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Run starten" }));
    expect((await within(form).findByRole("alert")).textContent).toBe(
      "Konflikt: user quota exceeded",
    );
    expect(started).not.toHaveBeenCalled();
  });

  it("cannot confirm a statement that was not shown", async () => {
    await open(backend("LEAN", null, { original: 500 }).fetchFn);
    await screen.findByText("Original nicht ladbar");
    const button = screen.getByRole("button", {
      name: "Zielaussage ablehnen",
    });
    expect((button as HTMLButtonElement).disabled).toBe(true);
  });

  it("asks for a reason instead of sending blank notes", async () => {
    const { fetchFn, posts } = backend();
    await open(fetchFn);
    await screen.findAllByText(LEAN);
    const form = screen.getByRole("form", { name: "Zielaussage prüfen" });
    fireEvent.change(within(form).getByLabelText("Anmerkungen"), {
      target: { value: "   " },
    });
    fireEvent.submit(form);
    expect(within(form).getByRole("alert").textContent).toContain("Begründung");
    expect(posts).toHaveLength(0);
  });

  it("shows why a review was refused", async () => {
    await open(backend("LEAN", null, { review: "not a person" }).fetchFn);
    await screen.findAllByText(LEAN);
    const form = screen.getByRole("form", { name: "Zielaussage prüfen" });
    for (const box of within(form).getAllByRole("checkbox"))
      fireEvent.click(box);
    fireEvent.submit(form);
    expect((await within(form).findByRole("alert")).textContent).toBe(
      "PERMISSION_DENIED: not a person",
    );
  });

  it("lets the latest review and statement decide", () => {
    const event = (type: string, payload: Record<string, unknown>) =>
      ({ type, run_id: PROBLEM_STREAM_ID, payload }) as EventEnvelope;
    const formalized = (id: string) =>
      event("problem.formalized", {
        problem_id: "p1",
        formal_statement_id: id,
        statement_hash: id,
      });
    const reviewed = (approved: boolean) =>
      event("statement.fidelity.reviewed", {
        formal_statement_id: "f1",
        approved,
      });
    const approval = (...events: EventEnvelope[]) =>
      foldProblems(
        [event("problem.created", { problem_id: "p1", title: "T" }), ...events],
        [],
      )[0]!.approved;
    expect(approval(formalized("f1"), reviewed(true))).toBe(true);
    expect(approval(formalized("f1"), reviewed(true), reviewed(false))).toBe(
      false,
    );
    expect(
      approval(formalized("f1"), reviewed(true), formalized("f2")),
    ).toBeNull();
  });

  it("explains that only Lean problems can be run", async () => {
    await open(backend("TEXT").fetchFn);
    expect(
      screen.getByText(/als Lean-Aussage importiertes Problem/),
    ).toBeDefined();
    expect(screen.queryByRole("form", { name: "Run starten" })).toBeNull();
  });
});
