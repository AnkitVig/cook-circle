/**
 * Errors from the CookCircle API are RFC 9457 problem details with a stable `code`
 * (services/api common/errors.py). This module is pure so it can be unit tested.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly body: Record<string, unknown>;

  constructor(status: number, body: unknown) {
    const obj = body && typeof body === 'object' ? (body as Record<string, unknown>) : {};
    const code =
      typeof obj.code === 'string' ? obj.code : status === 0 ? 'network' : `http_${status}`;
    super(typeof obj.title === 'string' ? obj.title : code);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.body = obj;
  }
}

export function isApiError(error: unknown, codeOrStatus?: string | number): error is ApiError {
  if (!(error instanceof ApiError)) return false;
  if (codeOrStatus === undefined) return true;
  return typeof codeOrStatus === 'number'
    ? error.status === codeOrStatus
    : error.code === codeOrStatus;
}

type FieldsResult<T> = { data?: T; error?: unknown; response?: Response };

/** Turns the generated client's `{ data, error, response }` into a value or a thrown ApiError. */
export async function unwrap<T>(promise: Promise<FieldsResult<T> | undefined>): Promise<T> {
  const result = await promise;
  const response = result?.response;
  if (response && response.ok) return result?.data as T;
  throw new ApiError(response?.status ?? 0, result?.error);
}

/** Retry policy for queries: never retry client errors (4xx); retry network/5xx twice. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false;
  return failureCount < 2;
}
