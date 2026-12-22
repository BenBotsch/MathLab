import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { ProblemExplorer } from "./components/ProblemExplorer";
import { foldProblems, PROBLEM_STREAM_ID } from "./problems";

let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
  runId = PROBLEM_STREAM_ID,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-12-08T12:00:00Z",
    type,
    schema_version: 1,
    run_id: runId,
    trace_id: "t",
    payload,
  };
}

const ORIGINAL = `sha256:${"a".repeat(64)}`;
const HASH = `sha256:${"b".repeat(64)}`;

function problemStream(): EventEnvelope[] {
  sequence = 0;
  return [
    envelope("problem.created", {
      problem_id: "p1",
      title: "Odd sum",
      input_format: "TEXT",
      original: ORIGINAL,
    }),
    envelope("problem.classified", {
      problem_id: "p1",
      domain: "algebra",
      methods: ["induction"],
      complexity: 1,
      classifier: "rules",
      classifier_version: "1",
    }),
    envelope("problem.classified", {
      problem_id: "p1",
      domain: "number_theory",
      methods: ["induction", "ring"],
      complexity: 2,
      classifier: "rules",
      classifier_version: "2",
    }),
    envelope("problem.variant.created", {
      problem_id: "p1",
      variant_id: "v1",
      kind: "SPECIALIZATION",
      variant: { description: "n = 3" },
    }),
  ];
}

function runEvents(): EventEnvelope[] {
  sequence = 0;
  return [
    envelope(
      "run.created",
      {
        problem_id: "p1",
        title: "Odd sum",
        mode: "PROOF",
        statement_id: "s1",
        statement_hash: HASH,
        lean_code: "theorem odd_sum (n : ℕ) : True",
      },
      "r1",
    ),
  ];
}

afterEach(cleanup);

describe("foldProblems", () => {
  it("joins register, classification, variants and runs", () => {
    const [p] = foldProblems(problemStream(), [
      { runId: "r1", events: runEvents() },
    ]);
    expect(p).toMatchObject({
      problemId: "p1",
      title: "Odd sum",
      inputFormat: "TEXT",
      original: ORIGINAL,
      classification: { domain: "number_theory", complexity: 2 },
      variants: [
        { variantId: "v1", kind: "SPECIALIZATION", description: "n = 3" },
      ],
      runs: [{ runId: "r1", statementHash: HASH }],
      targets: [{ statementHash: HASH }],
    });
  });

  it("lists a problem known only from a run", () => {
    const problems = foldProblems([], [{ runId: "r1", events: runEvents() }]);
    expect(problems.map((p) => [p.problemId, p.original])).toEqual([
      ["p1", null],
    ]);
  });
});

function backend(requests: { url: string; body: string | null }[] = []) {
  let stream = problemStream();
  const run = runEvents();
  return ((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    requests.push({ url, body: (init?.body as string | undefined) ?? null });
    let body: unknown = [];
    if (init?.method === "POST" && url.endsWith("/problems")) {
      sequence = stream.length;
      stream = [
        ...stream,
        envelope("problem.created", {
          problem_id: "p2",
          title: "New",
          input_format: "LATEX",
          original: ORIGINAL,
        }),
      ];
      body = {
        problem_id: "p2",
        stream_id: PROBLEM_STREAM_ID,
        event_id: "e",
        original: ORIGINAL,
      };
      return Promise.resolve(
        new Response(JSON.stringify(body), { status: 201 }),
      );
    }
    if (url.includes("/artifacts/"))
      return Promise.resolve(
        new Response("Die Summe der ersten n ungeraden Zahlen ist n².  "),
      );
    if (url.endsWith("/runs"))
      body = {
        runs: [{ run_id: "r1", status: "COMPLETED", last_sequence: 1 }],
      };
    else if (url.includes("after=0"))
      body = url.includes(PROBLEM_STREAM_ID) ? stream : run;
    return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
  }) as typeof fetch;
}

describe("ProblemExplorer", () => {
  it("shows original and formal statement side by side, the original read-only", async () => {
    render(<ProblemExplorer fetchFn={backend()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Odd sum" }));
    const detail = screen.getByRole("article", { name: "Problem Odd sum" });
    const original = within(detail).getByRole("region", {
      name: "Originalaussage",
    });
    const formal = within(detail).getByRole("region", {
      name: "Formale Zielaussage",
    });
    expect(original.parentElement).toBe(formal.parentElement);
    expect(
      await within(original).findByText(/ungeraden Zahlen ist n²/),
    ).toBeTruthy();
    expect(within(original).queryByRole("textbox")).toBeNull();
    expect(original.querySelector("[contenteditable]")).toBeNull();
    expect(formal.textContent).toContain("theorem odd_sum");
    expect(formal.textContent).toContain(HASH);
    expect(
      within(detail).getByRole("region", { name: "Klassifikation" })
        .textContent,
    ).toContain("number_theory");
    expect(
      within(detail).getByRole("region", { name: "Varianten" }).textContent,
    ).toContain("SPECIALIZATION: n = 3");
    expect(
      within(detail).getByRole("region", { name: "Runs" }).textContent,
    ).toContain("r1");
    expect(
      within(detail).getByRole("link", { name: "r1" }).getAttribute("href"),
    ).toBe("#/active-runs?run=r1");
  });

  it("names the fields the server refused (F-15.33)", async () => {
    const fallback = backend([]);
    const fetchFn: typeof fetch = async (input, init) =>
      init?.method === "POST"
        ? new Response(
            JSON.stringify({
              error: "VALIDATION_ERROR",
              message: "invalid request",
              trace_id: "t1",
              details: [
                {
                  loc: ["body", "title"],
                  msg: "String should have at most 500 characters",
                  type: "string_too_long",
                },
              ],
            }),
            { status: 422 },
          )
        : fallback(input, init);
    render(<ProblemExplorer fetchFn={fetchFn} />);
    const form = await screen.findByRole("form", {
      name: "Problem importieren",
    });
    fireEvent.change(within(form).getByLabelText("Titel"), {
      target: { value: "New" },
    });
    fireEvent.change(within(form).getByLabelText("Aussage"), {
      target: { value: "x" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Importieren" }));
    expect((await within(form).findByRole("alert")).textContent).toBe(
      "Eingabe abgelehnt: Titel (String should have at most 500 characters) (Trace-ID t1)",
    );
  });

  it("imports a problem and lists it afterwards", async () => {
    const requests: { url: string; body: string | null }[] = [];
    render(<ProblemExplorer fetchFn={backend(requests)} />);
    const form = await screen.findByRole("form", {
      name: "Problem importieren",
    });
    // Labels stand above their controls on the form grid (F-15.31).
    expect(form.classList.contains("form-grid")).toBe(true);
    fireEvent.change(within(form).getByLabelText("Format"), {
      target: { value: "LATEX" },
    });
    fireEvent.change(within(form).getByLabelText("Titel"), {
      target: { value: "New" },
    });
    fireEvent.change(within(form).getByLabelText("Aussage"), {
      target: { value: "x^2 \\ge 0" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Importieren" }));
    await waitFor(() =>
      expect(screen.getByRole("article", { name: "Problem New" })).toBeTruthy(),
    );
    const post = requests.find((r) => r.body !== null)!;
    expect(JSON.parse(post.body!)).toMatchObject({
      format: "LATEX",
      title: "New",
      content: "x^2 \\ge 0",
      informal_statement: null,
    });
  });
});
