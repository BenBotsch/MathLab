import { ApiRequestError } from "./apiError";

const TITLES: Readonly<Record<string, string>> = {
  VALIDATION_ERROR: "Eingabe abgelehnt",
  NOT_FOUND: "Nicht gefunden",
  METHOD_NOT_ALLOWED: "Aktion nicht möglich",
  FORBIDDEN: "Keine Berechtigung",
  CONFLICT: "Konflikt",
  DOMAIN_FAILURE: "Fachlich gescheitert",
  TIMEOUT: "Zeitüberschreitung",
  CANCELLED: "Abgebrochen",
  UNAVAILABLE: "Dienst nicht verfügbar",
  INTERNAL_ERROR: "Interner Serverfehler",
  HTTP_ERROR: "Serverfehler",
};

/** German message for a failed Control API call, without its trace ID. */
export function errorSummary(err: unknown): string {
  return err instanceof ApiRequestError
    ? `${TITLES[err.error] ?? err.error}: ${err.message}`
    : "Backend nicht erreichbar";
}

/** The message shown next to the control that sent the call, with the trace ID (F-15.29). */
export function errorText(err: unknown): string {
  const trace = err instanceof ApiRequestError ? err.traceId : null;
  return trace === null
    ? errorSummary(err)
    : `${errorSummary(err)} (Trace-ID ${trace})`;
}
