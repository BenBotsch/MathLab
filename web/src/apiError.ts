/** One field the schema check of the API refused (`details` of its error body). */
export interface FieldError {
  /** Where the value was: `body`, `title` or `query`, `limit`. */
  readonly loc: readonly (string | number)[];
  readonly msg: string;
  /** Pydantic's error type, e.g. `string_too_long`. */
  readonly type?: string;
}

/** A call the Control API refused or did not answer. */
export class ApiRequestError extends Error {
  constructor(
    readonly status: number,
    readonly error: string,
    message: string,
    readonly traceId: string | null = null,
    readonly fields: readonly FieldError[] = [],
  ) {
    super(message);
  }
}
