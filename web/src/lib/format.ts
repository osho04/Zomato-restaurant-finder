import type { Preferences, Restaurant } from "./types";

const integer = new Intl.NumberFormat("en-IN");

export function formatCount(value: number): string {
  return integer.format(value);
}

export function formatCost(costForTwo: number): string {
  return `₹${integer.format(costForTwo)} for two`;
}

export function formatVotes(votes: number): string {
  return `${integer.format(votes)} ${votes === 1 ? "vote" : "votes"}`;
}

export type RatingTier = "high" | "mid" | "low" | "new";

export function ratingTier(rating: number | null): RatingTier {
  if (rating === null) return "new";
  if (rating >= 4.0) return "high";
  if (rating >= 3.0) return "mid";
  return "low";
}

/** Location and address tell chain branches apart (UI-06). */
export function placeLabel(restaurant: Pick<Restaurant, "location" | "address">): string {
  return restaurant.address ? `${restaurant.location} · ${restaurant.address}` : restaurant.location;
}

/** Read-only chips saying which preferences a result answers (UI-03). */
export function describePreferences(prefs: Preferences): string[] {
  const budget = prefs.budget.charAt(0).toUpperCase() + prefs.budget.slice(1);
  const parts = [`${budget} budget`, prefs.cuisines.join(", ") || "Any cuisine"];
  if (prefs.min_rating !== null) parts.push(`Rated ${prefs.min_rating.toFixed(1)}+`);
  if (prefs.include_unrated) parts.push("New places included");
  if (prefs.extra_preferences) parts.push(`“${prefs.extra_preferences}”`);
  return parts;
}
