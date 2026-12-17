import { ApiRequestError } from "./api";

/** Short German message for a failed Control API call, shown next to the control that sent it. */
export function errorText(err: unknown): string {
  return err instanceof ApiRequestError
    ? `${err.error}: ${err.message}`
    : "Backend nicht erreichbar";
}
