/** Error carrying the API's JSON `{"error": "..."}` message and HTTP status. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
  }
}

/** fetch() for our API: JSON in/out, non-2xx responses become ApiError. */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { ...(init.body ? { 'Content-Type': 'application/json' } : {}), ...init.headers },
  })
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`
    try {
      message = (await response.json()).error ?? message
    } catch {
      // not JSON (e.g. the proxy couldn't reach Flask); keep the status text
    }
    throw new ApiError(response.status, message)
  }
  return response.status === 204 ? (undefined as T) : response.json()
}
