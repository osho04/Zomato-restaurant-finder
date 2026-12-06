// Forwards the preference form to the Python API. Keeping the hop on the server means the API's
// other endpoints stay private and the timeout can cover a slow LLM call plus the fallback.
import { API_URL, UNREACHABLE, isApiErrorBody } from "@/lib/server/backend";

const MAX_BODY_BYTES = 16 * 1024;
const TIMEOUT_MS = 90_000;

// Lets the hosting platform (Vercel) run this handler as long as TIMEOUT_MS. Must be a literal.
export const maxDuration = 90;

function errorResponse(status: number, code: string, message: string): Response {
  return Response.json({ error: { code, message } }, { status });
}

export async function POST(request: Request): Promise<Response> {
  const body = await request.text();
  if (new TextEncoder().encode(body).length > MAX_BODY_BYTES) {
    return errorResponse(413, "too_large", "That request is too large.");
  }

  let upstream: Response;
  try {
    upstream = await fetch(`${API_URL}/api/recommendations`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "TimeoutError") {
      return errorResponse(504, "timeout", "That took too long. Please try again.");
    }
    return Response.json({ error: UNREACHABLE }, { status: 502 });
  }

  const payload: unknown = await upstream.json().catch(() => null);
  if (payload === null || (!upstream.ok && !isApiErrorBody(payload))) {
    return errorResponse(502, "bad_gateway", "Something went wrong, please try again.");
  }
  return Response.json(payload, { status: upstream.status });
}
