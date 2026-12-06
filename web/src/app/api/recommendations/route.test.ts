// @vitest-environment node
import { describe, expect, it, vi } from "vitest";

import { POST } from "./route";

function post(body: string) {
  return POST(new Request("http://localhost/api/recommendations", { method: "POST", body }));
}

describe("POST /api/recommendations", () => {
  it("forwards the body and passes the API's answer through", async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ result: { recommendations: [] } }));
    vi.stubGlobal("fetch", fetchMock);
    const response = await post('{"location":"BTM","budget":"low"}');
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ result: { recommendations: [] } });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:8000/api/recommendations");
    expect(init.body).toBe('{"location":"BTM","budget":"low"}');
  });

  it("passes API errors through with their status", async () => {
    const error = { error: { code: "invalid_request", message: "Some preferences are missing or invalid." } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(error, { status: 422 })));
    const response = await post("{}");
    expect(response.status).toBe(422);
    expect(await response.json()).toEqual(error);
  });

  it("says how to start the API when it is down", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const response = await post("{}");
    expect(response.status).toBe(502);
    const body = await response.json();
    expect(body.error.code).toBe("api_unreachable");
    expect(body.error.command).toContain("uvicorn");
  });

  it("hides non-JSON upstream failures", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Traceback: secret", { status: 500 })));
    const response = await post("{}");
    expect(response.status).toBe(502);
    expect(await response.text()).not.toContain("secret");
  });

  it("rejects oversized bodies without calling the API", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const response = await post("x".repeat(20_000));
    expect(response.status).toBe(413);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
