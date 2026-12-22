/** A call the Control API refused or did not answer. */
export class ApiRequestError extends Error {
  constructor(
    readonly status: number,
    readonly error: string,
    message: string,
    readonly traceId: string | null = null,
  ) {
    super(message);
  }
}
