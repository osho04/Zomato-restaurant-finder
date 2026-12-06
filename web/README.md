# Table Finder web app

The Next.js front end for the restaurant recommender. It talks to the Python API in
`src/zomato_reco/api.py`; the Streamlit app in `app/` still works alongside it.

```
browser ──▶ Next.js (this folder, :3000) ──server-side──▶ FastAPI (:8000) ──▶ RecommendationService
```

The browser only ever calls Next.js. The page's server component fetches the form options
(`GET /api/meta`), and the route handler `src/app/api/recommendations/route.ts` forwards searches
(`POST /api/recommendations`). The Python API is never exposed to the browser.

## Run it

Needs Node.js 20+ and the project's Python environment (`pip install -e ".[dev]"` from the repo root).

```bash
# 1. Python API, from the repo root
uvicorn zomato_reco.api:app --port 8000
#    (LLM_PROVIDER=fake for offline demo picks without Groq calls)

# 2. Web app, from this folder
npm install
npm run dev        # http://localhost:3000, or: npm run build && npm start
```

If the API lives elsewhere, set `TABLE_FINDER_API_URL` (default `http://127.0.0.1:8000`).

## Checks

```bash
npm test           # Vitest + Testing Library
npm run typecheck
npm run lint
npm run build
```

## Layout

| Path | What |
|---|---|
| `src/app/page.tsx` | Prerendered shell; streams in the form options from the API |
| `src/app/api/recommendations/route.ts` | Server-side proxy to the Python API |
| `src/components/TableFinder.tsx` | Page layout, search state, mobile filter drawer |
| `src/components/PreferenceForm.tsx` | The preference form (sidebar and drawer) |
| `src/components/RestaurantCard.tsx` | Recommendation card, rank and rating badges |
| `src/components/states.tsx` | Hero, welcome, loading, results, empty and error states |
| `src/components/ui/` | Primitives: searchable selects, segmented control, switch, pills, banner |
| `src/app/globals.css` | Design tokens from `stitch_table_finder_bangalore/` as Tailwind theme |

All dataset and model text is rendered as React text, never as HTML.
