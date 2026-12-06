# Table Finder: AI-powered restaurant recommendations

Table Finder suggests restaurants in **Bangalore** that match what you're looking for: neighbourhood,
budget, cuisines, minimum rating and free-text wishes such as "family-friendly" or "outdoor seating".

It combines two steps:

1. **Deterministic filtering** over a real Zomato dataset (12,446 restaurants after cleaning and
   deduplication) narrows the choice to a small set of candidates. If too few match, filters are
   relaxed step by step and the UI says which ones.
2. **An LLM** ([Groq](https://console.groq.com), `openai/gpt-oss-120b` by default) ranks those
   candidates and writes a short explanation for each pick.

Every recommendation is checked against the candidate list, so the LLM can't invent restaurants.
If the LLM is unavailable, the app falls back to a rating-based ranking and says so.

```
browser ──▶ Next.js (web/) ──server-side──▶ FastAPI (zomato_reco.api) ──▶ RecommendationService ──▶ Groq
                                                                                 │
           Streamlit (app/) ─────────────────────────────────────────────────────┤
           CLI (python -m zomato_reco) ──────────────────────────────────────────┘
                                                              data/processed/restaurants.parquet
```

There are three front ends over the same engine: a **Next.js web app**, a **Streamlit app** and a
**CLI**.

## Project layout

```
src/zomato_reco/     Python package: config, ingestion, core (filtering, scoring, prompt,
                     validation, fallback), llm (Groq + offline fake client), services, api
app/                 Streamlit app
web/                 Next.js front end (talks to the FastAPI API)
scripts/             build_data.py (data pipeline), live_check.py (real Groq request)
data/processed/      Cleaned dataset (committed) and its data-quality report
tests/               pytest suite (offline by default)
docs/                Problem statement, architecture, edge cases, implementation and deployment plans
```

## Setup

Needs **Python 3.11+**. The web app also needs **Node.js 20+**.

```bash
git clone https://github.com/osho04/Zomato-restaurant-finder.git
cd Zomato-restaurant-finder

python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env      # Windows: copy .env.example .env
```

Open `.env` and set `GROQ_API_KEY` (create one at <https://console.groq.com/keys>). To try it with
no key and no network, set `LLM_PROVIDER=fake`. Picks then follow the rating score, with template explanations.

### Data

The cleaned dataset `data/processed/restaurants.parquet` is committed, so you can skip this step.
To rebuild it from the source dataset
([ManikaSaini/zomato-restaurant-recommendation](https://huggingface.co/datasets/ManikaSaini/zomato-restaurant-recommendation),
pinned to a fixed revision):

```bash
python scripts/build_data.py                 # downloads ~550 MB on the first run, then builds
python scripts/build_data.py --csv zomato.csv  # or build from a local copy of the raw CSV
```

This prints a data-quality report and saves it to `data/processed/data_quality_report.txt`.

## Running

### Web app (Next.js + FastAPI)

```bash
# Terminal 1, repo root: the API
uvicorn zomato_reco.api:app --port 8000

# Terminal 2: the web app
cd web
npm install
npm run dev        # http://localhost:3000
```

The browser only talks to Next.js, which calls the API from the server. If the API runs somewhere
else, set `TABLE_FINDER_API_URL` (default `http://127.0.0.1:8000`). API docs are served at
<http://localhost:8000/api/docs>.

### Streamlit app

```bash
streamlit run app/streamlit_app.py
```

### CLI

```bash
python -m zomato_reco Indiranagar medium --cuisine Italian --min-rating 4.0
python -m zomato_reco "Koramangala 5th Block" low --cuisine "South Indian" Chinese --extra "quick service"
python -m zomato_reco --help
```

| Argument | Meaning |
|---|---|
| `location` | Neighbourhood, e.g. `Indiranagar` |
| `budget` | `low`, `medium` or `high` (see the budget bands below) |
| `--cuisine NAME ...` | One or more cuisines; any of them may match. Repeatable |
| `--min-rating N` | Minimum rating, 0 to 5 |
| `--include-unrated` | Also consider new, unrated restaurants |
| `--extra TEXT` | Other wishes, e.g. `"family-friendly"` |

Exit codes: `0` for a result (including "no matches" and the fallback), `1` for a setup or internal
problem, `2` for input that can't be searched.

## Tests

```bash
pytest                    # offline suite; no API key or network needed
pytest -m live            # also calls the real Groq API (needs GROQ_API_KEY)
ruff check .

python scripts/live_check.py   # one real Groq request per effort level, with latency and tokens

cd web
npm test && npm run typecheck && npm run lint && npm run build
```

An evaluation set and script (`scripts/run_eval.py`) are planned for Phase 6 of
[docs/implementation-plan.md](docs/implementation-plan.md). They aren't written yet.

## Configuration

All settings come from environment variables or `.env`. Names aren't case-sensitive. Only
`GROQ_API_KEY` is needed, and only when `LLM_PROVIDER=groq`. Invalid values stop the app at
startup with a message naming the setting.

| Variable | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY` | (none) | Groq API key. Without it the app uses the rating-based fallback |
| `LLM_PROVIDER` | `groq` | `groq`, or `fake` for offline demo picks |
| `LLM_MODEL` | `openai/gpt-oss-120b` | Groq model; must support strict structured outputs (e.g. `openai/gpt-oss-20b`) |
| `LLM_EFFORT` | `medium` | Reasoning effort: `low`, `medium` or `high` |
| `LLM_MAX_TOKENS` | `4000` | Output token limit per request |
| `LLM_TIMEOUT_S` | `30` | LLM request timeout in seconds |
| `TOP_N` | `5` | Recommendations shown |
| `MAX_CANDIDATES` | `20` | Candidates sent to the LLM |
| `MIN_CANDIDATES` | `5` | Below this, filter relaxation starts |
| `BUDGET_LOW_MAX` | `300` | Low budget: cost for two ≤ ₹300 |
| `BUDGET_MEDIUM_MAX` | `600` | Medium: ₹300 to ₹600; high: above ₹600 |
| `RATING_VOTE_THRESHOLD` | `50` | `m` in the Bayesian weighted rating used for scoring |
| `DATA_PATH` | `data/processed/restaurants.parquet` | Cleaned dataset (relative paths resolve against the repo root) |
| `RAW_DATA_DIR` | `data/raw` | Download cache for the raw dataset |
| `HF_DATASET_REPO` | `ManikaSaini/zomato-restaurant-recommendation` | Source dataset |
| `HF_DATASET_REVISION` | pinned commit | Fixed so upstream changes can't silently alter the data |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |

The web app reads one variable of its own: `TABLE_FINDER_API_URL`.

## Deployment

The front end deploys to **Vercel** (root directory `web`) and the API to **Railway** (from the
`Dockerfile` and `railway.json` at the repo root). See
[docs/deployment-plan.md](docs/deployment-plan.md) for the step-by-step guide.

## Known limitations

- **Bangalore only.** The dataset covers restaurants in Bangalore.
- **Static data snapshot.** Ratings, prices and openings reflect when the Zomato data was
  collected, not today. Restaurants may have closed or changed.
- **About a quarter of restaurants have no rating** (new or unrated listings). They're excluded
  unless you choose "include unrated".
- **Cost is approximate** (the dataset's "cost for two"), so budget bands are a guide.
- **The LLM adds latency** (a few seconds per uncached search) and is subject to Groq's free-tier
  rate limits. Repeat searches are cached for 10 minutes.

## Documentation

- [docs/problemStatement.md](docs/problemStatement.md): what is being built and why
- [docs/architecture.md](docs/architecture.md): components, data flow and design decisions
- [docs/edge-case.md](docs/edge-case.md): edge cases and how each is handled (IDs such as `UI-01` appear in the code)
- [docs/implementation-plan.md](docs/implementation-plan.md): phases and progress
- [docs/deployment-plan.md](docs/deployment-plan.md): Vercel + Railway deployment
