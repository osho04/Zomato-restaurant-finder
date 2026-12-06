import { describe, expect, it } from "vitest";

import { describePreferences, formatCost, formatVotes, placeLabel, ratingTier } from "./format";

describe("format", () => {
  it("formats money and votes with Indian grouping", () => {
    expect(formatCost(800)).toBe("₹800 for two");
    expect(formatCost(150000)).toBe("₹1,50,000 for two");
    expect(formatVotes(1)).toBe("1 vote");
    expect(formatVotes(1245)).toBe("1,245 votes");
  });

  it.each([
    [null, "new"],
    [4.0, "high"],
    [3.9, "mid"],
    [3.0, "mid"],
    [2.9, "low"],
  ] as const)("rating %s is tier %s", (rating, tier) => {
    expect(ratingTier(rating)).toBe(tier);
  });

  it("joins location and address (UI-06)", () => {
    expect(placeLabel({ location: "BTM", address: "12 Main" })).toBe("BTM · 12 Main");
    expect(placeLabel({ location: "BTM", address: "" })).toBe("BTM");
  });

  it("describes the search as chips (UI-03)", () => {
    expect(
      describePreferences({
        location: "BTM",
        budget: "medium",
        cuisines: ["North Indian", "Chinese"],
        min_rating: 4,
        include_unrated: true,
        extra_preferences: "quiet",
      }),
    ).toEqual(["Medium budget", "North Indian, Chinese", "Rated 4.0+", "New places included", "“quiet”"]);
    expect(
      describePreferences({
        location: "BTM",
        budget: "low",
        cuisines: [],
        min_rating: null,
        include_unrated: false,
        extra_preferences: "",
      }),
    ).toEqual(["Low budget", "Any cuisine"]);
  });
});
