// Server-only access to the Python API. The browser never talks to it directly.
import type { ApiError, ApiErrorBody, Meta } from "../types";

export const API_URL = (process.env.TABLE_FINDER_API_URL ?? "http://127.0.0.1:8000").replace(
  /\/+$/,
  "",
);

export const API_START_COMMAND = "uvicorn zomato_reco.api:app --port 8000";

export const UNREACHABLE: ApiError = {
  code: "api_unreachable",
  message: "The recommendation service isn't running. Start it, then reload this page.",
  command: API_START_COMMAND,
};

export function isApiErrorBody(value: unknown): value is ApiErrorBody {
  if (typeof value !== "object" || value === null || !("error" in value)) return false;
  const error = (value as { error: unknown }).error;
  return typeof error === "object" && error !== null && "message" in error;
}

export type MetaResult = { ok: true; meta: Meta } | { ok: false; error: ApiError };

/** Form options from the API, fetched per request (the shell around it is prerendered). */
export async function getMeta(): Promise<MetaResult> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/meta`, { signal: AbortSignal.timeout(10_000) });
  } catch {
    return { ok: false, error: UNREACHABLE };
  }
  const body: unknown = await response.json().catch(() => null);
  if (response.ok && body && !isApiErrorBody(body)) return { ok: true, meta: body as Meta };
  if (isApiErrorBody(body)) return { ok: false, error: body.error };
  return {
    ok: false,
    error: { code: "internal_error", message: "Something went wrong, please try again." },
  };
}
