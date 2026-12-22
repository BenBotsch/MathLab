import { describe, expect, it } from "vitest";
import { importProblem } from "./api";
import { errorSummary } from "./errorText";
import limits from "./fixtures/validation-limits.json";
import { reasonText } from "./validationText";

const reason = (type: string, msg: string) =>
  reasonText({ loc: ["body", "x"], type, msg });

describe("German reasons (F-15.35)", () => {
  // tests/test_validation_messages.py holds these messages against the installed Pydantic.
  it.each(limits)(
    "says the limit of $type: $german",
    ({ type, msg, german }) => {
      expect(reason(type, msg)).toBe(german);
    },
  );

  it.each([
    ["ganze Zahl", ["int_type", "int_parsing", "int_from_float"]],
    ["eine Zahl", ["float_type", "float_parsing"]],
    ["endliche Zahl", ["finite_number"]],
    ["zu groß", ["int_parsing_size"]],
    ["Ja oder Nein", ["bool_type", "bool_parsing"]],
    ["ein Objekt", ["dict_type", "model_type", "model_attributes_type"]],
    ["eine Liste", ["list_type", "tuple_type"]],
    ["unbekannter Wert", ["enum", "literal_error"]],
    ["keine gültige ID", ["uuid_type", "uuid_parsing"]],
    ["fehlt", ["missing"]],
    ["nicht erlaubt", ["extra_forbidden"]],
    ["muss Text", ["string_type"]],
    ["ungültiges Format", ["string_pattern_mismatch"]],
    ["kein gültiges JSON", ["json_invalid"]],
  ])("says „%s“ for its types", (german, types) => {
    for (const type of types)
      expect(reason(type, "English text")).toContain(german);
  });

  it.each([
    ["value_error", "Value error, give exactly one of a and b"],
    ["constructor", "something new"],
    ["string_too_long", "String is too long"],
    ["less_than", "Input should be less than 1e+20"],
  ])("keeps the server message for %s it cannot say", (type, msg) => {
    expect(reason(type, msg)).toBe(msg);
  });

  it("takes the type from the response and names no position of bad JSON", async () => {
    const fetchFn: typeof fetch = async () =>
      new Response(
        JSON.stringify({
          error: "VALIDATION_ERROR",
          message: "invalid request",
          details: [
            {
              loc: ["body", 12],
              msg: "JSON decode error",
              type: "json_invalid",
            },
            { loc: ["body", "title"], msg: "Field required", type: "missing" },
          ],
        }),
        { status: 422 },
      );
    const failure = await importProblem(
      { format: "TEXT", title: "t", content: "c" },
      fetchFn,
    ).catch((err: unknown) => err);
    expect(errorSummary(failure)).toBe(
      "Eingabe abgelehnt: Anfrage (kein gültiges JSON); Titel (fehlt)",
    );
  });
});
