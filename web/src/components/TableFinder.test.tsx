import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { RecommendationResponse } from "@/lib/types";
import { META, recommendation, response } from "@/test/fixtures";

import { TableFinder } from "./TableFinder";

function mockApi(...replies: Array<{ status?: number; body: unknown } | "pending">) {
  const fetchMock = vi.fn();
  for (const reply of replies) {
    if (reply === "pending") fetchMock.mockReturnValueOnce(new Promise(() => {}));
    else fetchMock.mockResolvedValueOnce(Response.json(reply.body, { status: reply.status ?? 200 }));
  }
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function submit() {
  const user = userEvent.setup();
  const sidebar = screen.getByRole("complementary");
  await user.click(within(sidebar).getByRole("button", { name: "Get recommendations" }));
  return user;
}

describe("TableFinder", () => {
  it("shows the welcome panel before the first search", () => {
    render(<TableFinder meta={META} />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Find your next favourite table");
    expect(screen.getByText("Covers restaurants in Bangalore", { exact: false })).toBeInTheDocument(); // OPS-04
    expect(screen.getByText("12,446")).toBeInTheDocument();
    expect(screen.getByText("Low: up to ₹300 · Medium: ₹301–600 · High: over ₹600")).toBeInTheDocument();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
  });

  it("sends the form and shows the loading state, then the results", async () => {
    let resolve!: (value: Response) => void;
    const fetchMock = vi.fn<typeof fetch>(() => new Promise<Response>((r) => (resolve = r)));
    vi.stubGlobal("fetch", fetchMock);
    render(<TableFinder meta={META} />);
    const user = userEvent.setup();
    const sidebar = screen.getByRole("complementary");
    await user.click(within(sidebar).getByRole("button", { name: "Quick service" }));
    await user.type(within(sidebar).getByLabelText("Anything else?"), "near a park");
    await user.click(within(sidebar).getByRole("radio", { name: "High" }));
    await user.click(within(sidebar).getByRole("button", { name: "Get recommendations" }));

    expect(screen.getByRole("region", { name: "Loading recommendations" })).toBeInTheDocument();
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({
      location: "Banashankari",
      budget: "high",
      cuisines: [],
      min_rating: 0,
      include_unrated: false,
      extra: "near a park",
      picks: ["Quick service"],
    });

    resolve(Response.json(response()));
    expect(await screen.findByRole("heading", { name: "Top picks in Banashankari" })).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Jalsa" })).toBeInTheDocument();
    expect(screen.getByText("One great pick.")).toBeInTheDocument(); // summary
    expect(screen.getByText("1 pick found.")).toBeInTheDocument(); // screen-reader announcement
  });

  it("shows relaxations (UI-10) and marks only topped-up cards in an LLM result", async () => {
    mockApi({
      body: response({
        notices: ["No matches at 4.5+. Showing 4.0+."],
        result: {
          ...response().result,
          recommendations: [
            recommendation(),
            recommendation({ rank: 2, ai_explained: false, restaurant: { ...recommendation().restaurant, id: "r2", name: "Second" } }),
          ],
        },
      }),
    });
    render(<TableFinder meta={META} />);
    await submit();
    expect(await screen.findByText("No matches at 4.5+. Showing 4.0+.")).toBeInTheDocument();
    const cards = screen.getAllByRole("article");
    expect(cards[0]).not.toHaveTextContent("Not AI-explained");
    expect(cards[1]).toHaveTextContent("Not AI-explained");
  });

  it("shows one fallback notice and no per-card markers (UI-09)", async () => {
    const fallback = response();
    fallback.result = {
      ...fallback.result,
      source: "fallback",
      summary: null,
      recommendations: [recommendation({ ai_explained: false, explanation: "Rated 4.1 by 775 diners." })],
    };
    mockApi({ body: fallback });
    render(<TableFinder meta={META} />);
    await submit();
    expect(await screen.findByText(/AI explanations unavailable/)).toBeInTheDocument();
    expect(screen.getByRole("article")).not.toHaveTextContent("Not AI-explained");
    expect(screen.getByRole("article")).toHaveTextContent("At a glance");
  });

  it("offers popular neighbourhoods when nothing matches (UI-11), and searches one on click", async () => {
    const empty: RecommendationResponse = response({
      popular_locations: ["Koramangala 5th Block"],
    });
    empty.result = { ...empty.result, recommendations: [], summary: null, source: "fallback" };
    const fetchMock = mockApi({ body: empty }, { body: response() });
    render(<TableFinder meta={META} />);
    const user = await submit();
    expect(await screen.findByRole("heading", { name: "No picks found in Banashankari" })).toBeInTheDocument();
    expect(screen.queryByText(/AI explanations unavailable/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Koramangala 5th Block" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).location).toBe("Koramangala 5th Block");
  });

  it("shows API errors with suggestions and retries the same request", async () => {
    const fetchMock = mockApi(
      { status: 422, body: { error: { code: "invalid_preferences", message: "Unknown area.", suggestions: ["Indiranagar"] } } },
      { body: response() },
    );
    render(<TableFinder meta={META} />);
    const user = await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent("Unknown area.");
    expect(screen.getByRole("alert")).toHaveTextContent("Did you mean: Indiranagar?");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("article", { name: "Jalsa" })).toBeInTheDocument();
    expect(fetchMock.mock.calls[1][1].body).toBe(fetchMock.mock.calls[0][1].body);
  });

  it("explains a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    render(<TableFinder meta={META} />);
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't reach the server");
  });

  it("drops old results as soon as a new search starts (UI-03)", async () => {
    mockApi({ body: response() }, "pending");
    render(<TableFinder meta={META} />);
    await submit();
    expect(await screen.findByRole("article", { name: "Jalsa" })).toBeInTheDocument();
    await submit();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Loading recommendations" })).toBeInTheDocument();
  });
});
