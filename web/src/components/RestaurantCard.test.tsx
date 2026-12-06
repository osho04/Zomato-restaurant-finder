import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { recommendation, restaurant } from "@/test/fixtures";

import { NOT_AI_MARKER, RestaurantCard } from "./RestaurantCard";

describe("RestaurantCard", () => {
  it("shows every required field for the top pick", () => {
    render(<RestaurantCard item={recommendation()} markNotAi={false} />);
    const card = screen.getByRole("article", { name: "Jalsa" });
    expect(card).toHaveAttribute("data-top", "true");
    expect(within(card).getByText("Top pick")).toBeInTheDocument();
    expect(card).toHaveTextContent("Rank 1");
    expect(card).toHaveTextContent("Banashankari · 942, 21st Main Road, Banashankari");
    expect(card).toHaveTextContent("Rated 4.1");
    expect(card).toHaveTextContent("775 votes");
    expect(within(card).getByRole("list", { name: "Cuisines" })).toHaveTextContent("North IndianMughlai");
    expect(card).toHaveTextContent("Why it fits");
    expect(card).toHaveTextContent("Jalsa serves North Indian");
    expect(card).toHaveTextContent("₹800 for two");
    expect(card).toHaveTextContent("Table booking");
    expect(card).toHaveTextContent("Online order");
    expect(card).not.toHaveTextContent(NOT_AI_MARKER);
  });

  it("labels unrated places as new (UI-08) and handles missing data", () => {
    const item = recommendation({
      rank: 3,
      ai_explained: false,
      restaurant: restaurant({ rating: null, cost_for_two: null, cuisines: [], book_table: false, online_order: false }),
    });
    render(<RestaurantCard item={item} markNotAi />);
    const card = screen.getByRole("article");
    expect(card).not.toHaveAttribute("data-top");
    expect(card).not.toHaveTextContent("Top pick");
    expect(card).toHaveTextContent("New");
    expect(card).toHaveTextContent("no rating yet");
    expect(card).toHaveTextContent("Cost not listed");
    expect(card).toHaveTextContent("Cuisine not listed");
    expect(card).toHaveTextContent("At a glance");
    expect(card).toHaveTextContent(NOT_AI_MARKER);
    expect(card).not.toHaveTextContent("Table booking");
  });

  it("never reads model or dataset text as HTML (LLM-33)", () => {
    const nasty = '<img src=x onerror="alert(1)">';
    const { container } = render(
      <RestaurantCard
        item={recommendation({ explanation: nasty, restaurant: restaurant({ name: nasty }) })}
        markNotAi={false}
      />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(nasty, { selector: "p" })).toBeInTheDocument();
  });
});
