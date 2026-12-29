import { ApiRequestError, type FieldError } from "./apiError";
import { reasonText } from "./validationText";

const TITLES: Readonly<Record<string, string>> = {
  VALIDATION_ERROR: "Eingabe abgelehnt",
  NOT_FOUND: "Nicht gefunden",
  METHOD_NOT_ALLOWED: "Aktion nicht möglich",
  FORBIDDEN: "Keine Berechtigung",
  CONFLICT: "Konflikt",
  PAYLOAD_TOO_LARGE: "Anfrage zu groß",
  DOMAIN_FAILURE: "Fachlich gescheitert",
  TIMEOUT: "Zeitüberschreitung",
  CANCELLED: "Abgebrochen",
  UNAVAILABLE: "Dienst nicht verfügbar",
  INTERNAL_ERROR: "Interner Serverfehler",
  HTTP_ERROR: "Serverfehler",
};

/** API field names as the forms label them; other fields keep their API name. */
const FIELD_LABELS: Readonly<Record<string, string>> = {
  checklist: "Checkliste",
  content: "Aussage",
  exceptions: "Ausnahmen",
  format: "Format",
  informal_statement: "Informeller Text",
  max_tokens: "Token-Grenze",
  model: "Modell",
  model_calls: "Modellaufrufe",
  model_version: "Modellversion",
  notes: "Anmerkungen",
  parameters: "Parameter",
  prompt_version: "Promptversion",
  provider: "Provider",
  runtime_seconds: "Laufzeit in Sekunden",
  scope: "Einschränkungen",
  title: "Titel",
};

/** A large invalid request names this many fields and counts the rest. */
const MAX_NAMED_FIELDS = 5;

/** `Titel (…)` for `["body", "title"]`; a check of the whole request names no field. */
function fieldText(error: FieldError): string {
  const reason = reasonText(error);
  // For unreadable JSON the location is a character position, not a field.
  const path =
    error.type === "json_invalid" ? [] : error.loc.slice(1).map(String);
  const first = path[0];
  if (first === undefined) return `Anfrage (${reason})`;
  const label = Object.hasOwn(FIELD_LABELS, first)
    ? FIELD_LABELS[first]
    : first;
  return `${[label, ...path.slice(1)].join(".")} (${reason})`;
}

function detail(err: ApiRequestError): string {
  if (err.fields.length === 0) return err.message;
  const named = err.fields.slice(0, MAX_NAMED_FIELDS).map(fieldText);
  const rest = err.fields.length - named.length;
  return named.join("; ") + (rest > 0 ? `; ${rest} weitere` : "");
}

/** German message for a failed Control API call, without its trace ID. */
export function errorSummary(err: unknown): string {
  return err instanceof ApiRequestError
    ? `${TITLES[err.error] ?? err.error}: ${detail(err)}`
    : "Backend nicht erreichbar";
}

/** The message shown next to the control that sent the call, with the trace ID (F-15.29). */
export function errorText(err: unknown): string {
  const trace = err instanceof ApiRequestError ? err.traceId : null;
  return trace === null
    ? errorSummary(err)
    : `${errorSummary(err)} (Trace-ID ${trace})`;
}
