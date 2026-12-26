import { describe, expect, it } from "vitest";
import { importProblem } from "./api";
import { ApiRequestError, type FieldError } from "./apiError";
import { errorSummary, errorText } from "./errorText";

const refused = (fields: FieldError[]) =>
  new ApiRequestError(422, "VALIDATION_ERROR", "invalid request", "t1", fields);

describe("refused fields (F-15.33)", () => {
  it("names each field as the forms label it, with the reason", () => {
    expect(
      errorText(
        refused([
          { loc: ["body", "title"], msg: "too long" },
          { loc: ["body", "checklist", "UNKNOWN"], msg: "not a boolean" },
          { loc: ["query", "limit"], msg: "too large" },
        ]),
      ),
    ).toBe(
      "Eingabe abgelehnt: Titel (too long); Checkliste.UNKNOWN (not a boolean); limit (too large) (Trace-ID t1)",
    );
  });

  it("names the request for a check without a field and keeps odd names", () => {
    expect(
      errorSummary(
        refused([
          { loc: ["body"], msg: "one of two" },
          { loc: ["body", "constructor"], msg: "unknown" },
        ]),
      ),
    ).toBe("Eingabe abgelehnt: Anfrage (one of two); constructor (unknown)");
  });

  it("names the fields of the model profile form", () => {
    const fields = [
      "provider",
      "model",
      "model_version",
      "prompt_version",
      "parameters",
    ].map((name) => ({ loc: ["body", name], msg: "bad" }));
    expect(errorSummary(refused(fields))).toBe(
      "Eingabe abgelehnt: Provider (bad); Modell (bad); Modellversion (bad); Promptversion (bad); Parameter (bad)",
    );
  });

  it("counts the fields beyond the fifth", () => {
    const fields = Array.from({ length: 7 }, (_, i) => ({
      loc: ["body", `f${i}`],
      msg: "bad",
    }));
    expect(errorSummary(refused(fields))).toContain("f4 (bad); 2 weitere");
    expect(errorSummary(refused(fields))).not.toContain("f5");
  });

  it("keeps the server message without field details", () => {
    expect(errorSummary(refused([]))).toBe(
      "Eingabe abgelehnt: invalid request",
    );
  });

  const valid = { loc: ["body", "title"], msg: "too long" };

  it.each([
    [undefined, []],
    ["text", []],
    [[null, { loc: "body" }, { loc: [{}], msg: "x" }, { loc: ["body"] }], []],
    [[null, valid, { loc: ["body"] }], [valid]],
  ])("drops malformed details %j", async (details, fields) => {
    const fetchFn: typeof fetch = async () =>
      new Response(
        JSON.stringify({
          error: "VALIDATION_ERROR",
          message: "invalid request",
          details,
        }),
        { status: 422 },
      );
    const failed = importProblem(
      { format: "TEXT", title: "t", content: "c" },
      fetchFn,
    );
    await expect(failed).rejects.toMatchObject({ fields });
  });
});

it("names a request above the size limit of its endpoint (F-14.29)", () => {
  const err = new ApiRequestError(
    413,
    "PAYLOAD_TOO_LARGE",
    "request body is larger than 4194304 bytes",
    "t1",
  );
  expect(errorSummary(err)).toBe(
    "Anfrage zu groß: request body is larger than 4194304 bytes",
  );
});
