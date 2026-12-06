# Problem Statement: AI-Powered Restaurant Recommendation System (Zomato Use Case)

> **Purpose of this file:** the single source of context for this project. It covers what we are building, why, the data we use, how the system works and which decisions are still open. Read it before starting any work on the project, and update it when scope or decisions change.

---

## 1. Overview

We are building an **AI-powered restaurant recommendation service** inspired by Zomato. The system suggests restaurants that match a user's preferences by combining:

- **Structured data**: a real-world Zomato restaurant dataset, filtered on hard criteria (location, budget, cuisine, rating).
- **A Large Language Model (LLM)**: ranks the filtered candidates and writes personalized, human-like explanations of why each one fits.

Deterministic filtering narrows the dataset to a small, relevant candidate set. The LLM then does the soft reasoning: weighing trade-offs, reading free-text preferences such as "family-friendly" or "quick service", and explaining its choices.

## 2. Objectives

The application must:

1. **Take user preferences**: location, budget, cuisine, minimum rating and optional free-text preferences.
2. **Use a real-world dataset** of restaurants (see section 4).
3. **Use an LLM** to generate personalized, ranked recommendations with explanations.
4. **Display clear, useful results** to the user.

## 3. System Workflow

```
┌──────────────┐   ┌────────────┐   ┌───────────────────┐   ┌────────────────────┐   ┌────────────────┐
│ 1. Data      │──▶│ 2. User    │──▶│ 3. Integration    │──▶│ 4. Recommendation  │──▶│ 5. Output      │
│    Ingestion │   │    Input   │   │    Layer (filter  │   │    Engine (LLM     │   │    Display     │
│              │   │            │   │    + prompt)      │   │    rank + explain) │   │                │
└──────────────┘   └────────────┘   └───────────────────┘   └────────────────────┘   └────────────────┘
```

### 3.1 Data Ingestion
- Load the Zomato dataset from Hugging Face: <https://huggingface.co/datasets/ManikaSaini/zomato-restaurant-recommendation>
- Preprocess and clean it (see section 4.3).
- Extract the relevant fields: restaurant name, location, cuisine, cost, rating and so on.

### 3.2 User Input
Collect these preferences:

| Preference | Type | Example |
|---|---|---|
| Location | Required | Indiranagar, Koramangala, BTM (see the note in section 4.2) |
| Budget | Required | `low` / `medium` / `high` |
| Cuisine | Required or optional | Italian, Chinese, North Indian |
| Minimum rating | Optional | 4.0 |
| Additional preferences | Optional, free text | "family-friendly", "quick service", "outdoor seating" |

### 3.3 Integration Layer
- Filter and prepare the restaurant data that matches the user's input.
- Pass the structured results into an LLM prompt.
- Design a prompt that helps the LLM reason about and rank the options.

### 3.4 Recommendation Engine
Use the LLM to:
- **Rank** the candidate restaurants.
- **Explain** why each recommendation fits the user's preferences.
- *(Optional)* **Summarize** the choices overall.

### 3.5 Output Display
Show the top recommendations in a user-friendly format. Each one includes:
- Restaurant name
- Cuisine
- Rating
- Estimated cost
- AI-generated explanation

## 4. Dataset

### 4.1 Source and size
- **Hugging Face ID:** `ManikaSaini/zomato-restaurant-recommendation`
- **File:** a single `zomato.csv` (about 574 MB), one `train` split
- **Rows:** 51,717 raw rows → **12,446 unique restaurants** after cleaning and deduplication (confirmed in Phase 1: 21 rows with a null `location` dropped; dedup on `name` + normalized address)

### 4.2 Schema (17 columns, all strings except `votes`)

| Column | Example | Use in project |
|---|---|---|
| `name` | Jalsa | **Output**: restaurant name |
| `location` | Banashankari | **Filter**: neighbourhood (93 unique values) |
| `listed_in(city)` | Banashankari | Filter or grouping: broader area (30 unique values) |
| `cuisines` | North Indian, Mughlai, Chinese | **Filter + output**: comma-separated list |
| `approx_cost(for two people)` | 800, `1,000` | **Filter (budget) + output** |
| `rate` | `4.1/5`, `3.9 /5`, `NEW`, `-` | **Filter (min rating) + output** |
| `votes` | 775 | Ranking signal (popularity, confidence in rating) |
| `rest_type` | Casual Dining, Quick Bites | LLM context (e.g. "quick service") |
| `listed_in(type)` | Delivery, Dine-out, Buffet, Cafes… | LLM context, possible filter (7 values) |
| `online_order` | Yes / No | LLM context, possible filter |
| `book_table` | Yes / No | LLM context, possible filter |
| `dish_liked` | Pasta, Lunch Buffet, … | LLM context (popular dishes) |
| `reviews_list` | `[('Rated 4.0', 'RATED\n …'), …]` | LLM context (trimmed review snippets) |
| `address` | 942, 21st Main Road, … | Optional output |
| `menu_item` | `[]` (often empty) | Probably drop |
| `url`, `phone` | — | Optional output or drop |

> ⚠️ **Location scope:** every row in this dataset is a restaurant in **Bangalore**. The `location` and `listed_in(city)` columns hold **Bangalore neighbourhoods** (BTM, Koramangala, Indiranagar, HSR, Whitefield…), not cities. The original brief's examples ("Delhi, Bangalore") therefore cannot be served by this dataset. The location input should list Bangalore neighbourhoods, or the scope must be widened with another dataset (see section 8).

### 4.3 Known data-quality issues and the cleaning they need

| Issue | Cleaning step |
|---|---|
| `rate` has mixed formats (`4.1/5`, `4.1 /5`), plus `NEW`, `-` and about 7,775 nulls | Parse to a float. Treat `NEW`, `-` and null as "unrated" (keep the restaurant but flag it, or exclude it when a minimum rating is set). |
| `approx_cost(for two people)` is a string with thousands separators (`1,000`) and about 346 nulls | Strip commas, cast to int, drop or flag nulls. |
| **Duplicate restaurants**: the same restaurant appears once per `listed_in(type)` and `listed_in(city)` combination | Deduplicate, e.g. on `name` + `address`. Merge the `listed_in(type)` values into a list if useful. |
| `cuisines`, `rest_type` and `dish_liked` are comma-separated strings with some nulls | Split into normalized lists (trimmed, lower-cased for matching). |
| `reviews_list` is a large stringified Python list and makes up most of the file size | Parse safely (no `eval`) or drop it. If kept, store only a few short snippets for LLM context. |
| Large file (about 574 MB) | Preprocess once and cache a cleaned, slim version (e.g. Parquet or SQLite) for fast startup. |

### 4.4 Budget mapping (proposed default)
Cost is "approximate cost for two people" in INR. Most values fall between ₹200 and ₹800.

| Budget | Approx. cost for two (INR) |
|---|---|
| `low` | ≤ 300 |
| `medium` | 301 – 600 |
| `high` | > 600 |

*Tuned in Phase 1 against the cleaned data: the original ≤400 / 401–800 / >800 split was 59% / 31% / 10%; these thresholds give 41% / 39% / 19%. Costs cluster at round values (₹200, ₹300, ₹400, ₹500, ₹600), median ₹400.*

## 5. Recommendation Logic and Prompt Design

### 5.1 Two-stage approach
1. **Deterministic pre-filter (code):** location, budget band, cuisine match and minimum rating. Sort by a simple score (e.g. rating weighted by votes) and cap the candidates at **about 15–30** so the prompt stays small, cheap and focused.
2. **LLM re-rank and explain:** send the candidates as compact structured data (JSON or a table) together with the user's preferences, including the free-text ones. Ask for the top *N* (e.g. 5), each with a short explanation.

### 5.2 Prompt guidelines
- Give the LLM a clear role: an expert local food guide.
- Include the user's preferences verbatim and the candidate list with only the fields it needs (name, cuisines, rating, votes, cost, rest_type, type, online_order, book_table, dish_liked, a few review snippets).
- Instruct it to **only recommend restaurants from the supplied list**, never invent restaurants or facts.
- Request **structured output** (JSON) so the UI can render it reliably. For example:
  ```json
  {
    "recommendations": [
      {"name": "...", "rank": 1, "explanation": "..."}
    ],
    "summary": "optional short overview of the choices"
  }
  ```
- Fill in rating, cost and cuisine **from the dataset, not from the LLM output**, so the numbers shown are always accurate.

### 5.3 Edge cases to handle
- **No matches:** relax the filters step by step (rating, then budget, then cuisine) and tell the user what was relaxed.
- **Too few candidates:** return what exists without padding the list.
- **LLM failure or timeout, or malformed output:** fall back to the deterministic ranking with a generic message.
- **Hallucinated names:** validate every returned name against the candidate list and drop any that don't match.
- **Unrated (`NEW`) restaurants:** decide whether to include them, and label them clearly if they are included.

## 6. Output Specification

Each recommendation card or row shows:

| Field | Source |
|---|---|
| Rank | LLM |
| Restaurant name | Dataset |
| Cuisine(s) | Dataset |
| Rating (and votes) | Dataset |
| Estimated cost for two | Dataset |
| Why it fits | LLM explanation |

Plus an optional overall summary from the LLM.

## 7. Success Criteria

- Recommendations **respect the hard filters** (location, budget, cuisine, minimum rating), or the user is told clearly when a filter was relaxed.
- Every recommended restaurant **exists in the dataset**: no hallucinations.
- Explanations are **specific**: they refer to the user's actual preferences and the restaurant's real attributes.
- Results come back fast enough for interactive use (target: a few seconds).
- The output is clean, readable and consistent from run to run.

## 8. Open Decisions

These are not specified in the original brief. Proposed answers for all of them are in [`architecture.md` §11](./architecture.md#11-decisions-log). Update both files when a decision is confirmed.

| # | Decision | Options / notes | Status |
|---|---|---|---|
| 1 | Tech stack / language | e.g. Python (pandas + `datasets`) | Open |
| 2 | User interface | CLI, Streamlit/Gradio, or web frontend + API | Open |
| 3 | LLM provider and model | Hosted API vs. local model | Open |
| 4 | Location scope | Bangalore neighbourhoods only (matches dataset) vs. adding a multi-city dataset | Open |
| 5 | Budget thresholds | Proposed defaults in section 4.4 | Open |
| 6 | Handling of unrated restaurants | Exclude / include with label | Open |
| 7 | Storage of cleaned data | Parquet / SQLite / in-memory | Open |
| 8 | Number of recommendations shown | e.g. top 5 | Open |

## 9. Out of Scope (unless added later)

- User accounts, login or saved preference history
- Real-time data from Zomato (the dataset is a static snapshot)
- Ordering, booking or payment flows
- Training or fine-tuning a custom model

## 10. Reference

- Original brief: [`docs/problemStatement.txt`](./problemStatement.txt)
- Dataset: <https://huggingface.co/datasets/ManikaSaini/zomato-restaurant-recommendation>
