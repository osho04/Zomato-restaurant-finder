import type { Meta, Recommendation, RecommendationResponse, Restaurant } from "@/lib/types";

export function restaurant(overrides: Partial<Restaurant> = {}): Restaurant {
  return {
    id: "r1",
    name: "Jalsa",
    address: "942, 21st Main Road, Banashankari",
    location: "Banashankari",
    areas: ["Banashankari"],
    cuisines: ["North Indian", "Mughlai"],
    rest_types: ["Casual Dining"],
    listing_types: ["Buffet"],
    rating: 4.1,
    votes: 775,
    cost_for_two: 800,
    budget_band: "high",
    online_order: true,
    book_table: true,
    dishes_liked: [],
    review_snippets: [],
    score: 4.0,
    ...overrides,
  };
}

export function recommendation(overrides: Partial<Recommendation> = {}): Recommendation {
  return {
    rank: 1,
    restaurant: restaurant(),
    explanation: "Jalsa serves North Indian in Banashankari and is rated 4.1.",
    ai_explained: true,
    ...overrides,
  };
}

export const META: Meta = {
  app_name: "Table Finder",
  header_note: "Covers restaurants in Bangalore. Data from a static Zomato dataset snapshot.",
  locations: ["Banashankari", "Indiranagar", "Koramangala 5th Block"],
  default_location: "Banashankari",
  popular_locations: ["Koramangala 5th Block", "Indiranagar"],
  cuisines: ["Chinese", "Italian", "North Indian"],
  budgets: [
    { value: "low", label: "Low", range: "up to ₹300" },
    { value: "medium", label: "Medium", range: "₹301–600" },
    { value: "high", label: "High", range: "over ₹600" },
  ],
  default_budget: "medium",
  quick_picks: ["Family-friendly", "Quick service"],
  max_extra_chars: 300,
  stats: { restaurants: 12446, neighbourhoods: 93, cuisines: 107 },
};

export function response(overrides: Partial<RecommendationResponse> = {}): RecommendationResponse {
  return {
    preferences: {
      location: "Banashankari",
      budget: "medium",
      cuisines: [],
      min_rating: null,
      include_unrated: false,
      extra_preferences: "",
    },
    result: {
      recommendations: [recommendation()],
      summary: "One great pick.",
      relaxations: [],
      source: "llm",
      latency_ms: 12,
    },
    notices: [],
    popular_locations: [],
    wishes_truncated: false,
    ...overrides,
  };
}
