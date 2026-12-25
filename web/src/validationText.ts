// German reasons for the server's field check (F-15.35). The server sends Pydantic's error
// `type` and an English `msg`; the type picks the sentence, the message only holds the limit.

import type { FieldError } from "./apiError";

const PLAIN: Readonly<Record<string, string>> = {
  missing: "fehlt",
  extra_forbidden: "ist nicht erlaubt",
  string_type: "muss Text sein",
  int_type: "muss eine ganze Zahl sein",
  int_parsing: "muss eine ganze Zahl sein",
  int_from_float: "muss eine ganze Zahl sein",
  int_parsing_size: "ist zu groß",
  float_type: "muss eine Zahl sein",
  float_parsing: "muss eine Zahl sein",
  finite_number: "muss eine endliche Zahl sein",
  bool_type: "muss Ja oder Nein sein",
  bool_parsing: "muss Ja oder Nein sein",
  dict_type: "muss ein Objekt sein",
  model_type: "muss ein Objekt sein",
  model_attributes_type: "muss ein Objekt sein",
  list_type: "muss eine Liste sein",
  tuple_type: "muss eine Liste sein",
  enum: "unbekannter Wert",
  literal_error: "unbekannter Wert",
  uuid_type: "keine gültige ID",
  uuid_parsing: "keine gültige ID",
  string_pattern_mismatch: "hat ein ungültiges Format",
  json_invalid: "kein gültiges JSON",
};

/** Sentences around the limit that Pydantic names in its message. */
const LIMITED: Readonly<Record<string, (limit: string) => string>> = {
  string_too_short: (n) => `mindestens ${n} Zeichen`,
  string_too_long: (n) => `höchstens ${n} Zeichen`,
  too_short: (n) => `mindestens ${n} ${n === "1" ? "Eintrag" : "Einträge"}`,
  too_long: (n) => `höchstens ${n} ${n === "1" ? "Eintrag" : "Einträge"}`,
  greater_than_equal: (n) => `mindestens ${n}`,
  less_than_equal: (n) => `höchstens ${n}`,
  greater_than: (n) => `muss größer als ${n} sein`,
  less_than: (n) => `muss kleiner als ${n} sein`,
};

const LIMIT =
  /(?:at least|at most|greater than(?: or equal to)?|less than(?: or equal to)?) (-?\d+(?:\.\d+)?)(?![\d.eE])/;

/** The German reason; an unknown type or an unreadable limit keeps the server's message. */
export function reasonText({ type, msg }: FieldError): string {
  if (type === undefined) return msg;
  if (Object.hasOwn(PLAIN, type)) return PLAIN[type] ?? msg;
  const sentence = Object.hasOwn(LIMITED, type) ? LIMITED[type] : undefined;
  const limit = LIMIT.exec(msg)?.[1];
  return sentence === undefined || limit === undefined
    ? msg
    : sentence(limit.replace(".", ","));
}
