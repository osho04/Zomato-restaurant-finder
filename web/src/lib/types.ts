// Shapes of the Python API (src/zomato_reco/api.py and src/zomato_reco/models.py).

export type Budget = "low" | "medium" | "high";

export interface Restaurant {
  id: string;
  name: string;
  address: string;
  location: string;
  areas: string[];
  cuisines: string[];
  rest_types: string[];
  listing_types: string[];
  rating: number | null; // null = unrated ("New")
  votes: number;
  cost_for_two: number | null;
  budget_band: Budget | null;
  online_order: boolean;
  book_table: boolean;
  dishes_liked: string[];
  review_snippets: string[];
  score: number;
}

export interface Recommendation {
  rank: number;
  restaurant: Restaurant;
  explanation: string;
  /** False for cards filled in from the rating order or by the fallback ranker. */
  ai_explained: boolean;
}

export interface RecommendationResult {
  recommendations: Recommendation[];
  summary: string | null;
  relaxations: string[];
  source: "llm" | "fallback";
  latency_ms: number;
}

export interface Preferences {
  location: string;
  budget: Budget;
  cuisines: string[];
  min_rating: number | null;
  include_unrated: boolean;
  extra_preferences: string;
}

export interface RecommendationRequest {
  location: string;
  budget: Budget;
  cuisines: string[];
  min_rating: number; // 0 = any
  include_unrated: boolean;
  extra: string;
  picks: string[];
}

export interface RecommendationResponse {
  preferences: Preferences;
  result: RecommendationResult;
  notices: string[];
  popular_locations: string[];
  wishes_truncated: boolean;
}

export interface BudgetOption {
  value: Budget;
  label: string;
  range: string;
}

export interface Meta {
  app_name: string;
  header_note: string;
  locations: string[];
  default_location: string | null;
  popular_locations: string[];
  cuisines: string[];
  budgets: BudgetOption[];
  default_budget: Budget;
  quick_picks: string[];
  max_extra_chars: number;
  stats: { restaurants: number; neighbourhoods: number; cuisines: number };
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    suggestions?: string[];
    command?: string;
    detail?: string;
    problems?: string[];
    fields?: string[];
  };
}

export type ApiError = ApiErrorBody["error"];
