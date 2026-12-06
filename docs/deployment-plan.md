# Deployment plan: Table Finder

How to put Table Finder online on free plans: the **Next.js front end on Vercel** and the
**FastAPI backend on Railway**. The Streamlit app in `app/` is not deployed.

## 1. Target architecture

```
browser ──▶ Vercel: Next.js (web/) ──server-side fetch──▶ Railway: FastAPI (zomato_reco.api) ──▶ Groq API
                                     TABLE_FINDER_API_URL                 │
                                                                          └─ data/processed/restaurants.parquet
                                                                             (baked into the image)
```

- The browser only talks to Vercel. Next.js reaches the API on the server side, from the page's
  server component (`GET /api/meta`) and from the route handler
  `web/src/app/api/recommendations/route.ts` (`POST /api/recommendations`). Because of this, no
  CORS setup is needed.
- The API loads the restaurant data **once at startup** (`load_backend()` in
  `src/zomato_reco/api.py`). If the data file is missing, every call returns
  `503 data_not_ready`.
- Groq is the LLM. If it fails or has no key, the API falls back to deterministic ranking
  (LLM-01), so the site keeps working with lower-quality picks.

| Component | Host | Plan | Root directory | Start |
|---|---|---|---|---|
| Front end | Vercel | Hobby (free) | `web` | managed by Vercel (`next build` / `next start`) |
| Backend | Railway | Trial, then Free | `/` (repo root) | `Dockerfile` → `uvicorn` on `$PORT` |
| LLM | Groq | Free tier | n/a | API key |

> **About cost.** Vercel Hobby and the Groq free tier cost nothing. Railway is **not free with no
> conditions**: new accounts get a one-time trial credit, and after that the Free plan gives a
> small monthly usage credit with limits on RAM and CPU. This API is small: one process, a 2.5 MB
> Parquet file, no database. It should fit, but check the current terms at
> <https://railway.com/pricing> and watch the usage page for the first week (step 6.3).

## 2. Blockers to fix before the first deploy

These come from the current code and repo state. Each one breaks the deploy if it's skipped.

| # | Problem | Fix |
|---|---|---|
| B1 | `/data/` is git-ignored, so Railway would build without `restaurants.parquet` and every API call would return `503 data_not_ready`. Building the data on the server is impractical, because the raw download is about 550 MB. | Commit only the processed file (2.5 MB). See step 3.1. |
| B2 | `pyproject.toml` declares `readme = "docs/problemStatement.md"`. A Docker build that copies only `src/` fails at `pip install`. | The Dockerfile copies that file as well (step 3.2). |
| B3 | `config.py` finds the project root as `Path(__file__).parents[2]`. A normal (non-editable) install puts the package in `site-packages`, so relative data paths would resolve to the wrong place. | Install with `pip install -e .`, and also set `DATA_PATH` to an absolute path (step 3.2). |
| B4 | uvicorn listens on `127.0.0.1:8000` by default. Railway sends traffic to `$PORT` on `0.0.0.0`. | The start command binds `--host 0.0.0.0 --port ${PORT}`. |
| B5 | The repo has no commits and no GitHub remote. Both Vercel and Railway deploy from GitHub. | Step 3.4. |

## 3. Prepare the repository

### 3.1 Commit the processed data (B1)

In `.gitignore`, replace the `/data/` line with:

```gitignore
# Raw download (~550 MB) is reproducible via scripts/build_data.py; the processed Parquet is
# committed because the API needs it at startup.
/data/raw/
```

Then build the data if needed and check that the file exists:

```bash
python scripts/build_data.py            # only if data/processed/restaurants.parquet is missing
git add data/processed/restaurants.parquet data/processed/data_quality_report.txt
```

### 3.2 Add a `Dockerfile` at the repo root (B2, B3, B4)

A Dockerfile gives a reproducible build that doesn't depend on Railway's auto-detection.

```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_PATH=/app/data/processed/restaurants.parquet

WORKDIR /app

# Only what the API needs. pyproject's readme must exist or the install fails (B2).
COPY pyproject.toml ./
COPY docs/problemStatement.md docs/problemStatement.md
COPY src/ src/
RUN pip install -e .

COPY data/processed/restaurants.parquet data/processed/restaurants.parquet

# Railway injects PORT. Default to 8000 for a local `docker run`.
CMD ["sh", "-c", "uvicorn zomato_reco.api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
```

### 3.3 Add a `.dockerignore` at the repo root

This keeps the build context small. Railway uploads the repo, and `web/node_modules` must never
be sent with it.

```
.git
.venv
venv
**/__pycache__
**/.pytest_cache
.ruff_cache
.env
web/
app/
tests/
scripts/
stitch_table_finder_bangalore/
data/raw/
```

### 3.4 Add `railway.json` at the repo root (optional but recommended)

This stores the Railway settings in the repo, so you don't have to set them by hand in the
dashboard:

```json
{
  "$schema": "https://railway.com/railway.schema.json",
  "build": {
    "builder": "DOCKERFILE",
    "dockerfilePath": "Dockerfile",
    "watchPatterns": ["src/**", "data/processed/**", "pyproject.toml", "Dockerfile"]
  },
  "deploy": {
    "healthcheckPath": "/api/health",
    "healthcheckTimeout": 60,
    "restartPolicyType": "ON_FAILURE",
    "restartPolicyMaxRetries": 3
  }
}
```

`watchPatterns` stops front-end-only commits from redeploying the backend.

### 3.5 Set the Vercel route timeout (front end)

The proxy route waits up to 90 s for the API (`TIMEOUT_MS` in `route.ts`). The Vercel function
must be allowed to run that long. Add this to `web/src/app/api/recommendations/route.ts`:

```ts
export const maxDuration = 90; // seconds; matches TIMEOUT_MS. Hobby allows this with Fluid compute.
```

### 3.6 Verify locally, then push to GitHub (B5)

```bash
# Backend tests and lint
pip install -e ".[dev]"
pytest
ruff check .

# Front-end checks
cd web && npm ci && npm test && npm run typecheck && npm run lint && npm run build && cd ..

# The container behaves the way Railway will run it
docker build -t table-finder-api .
docker run --rm -p 8000:8000 -e GROQ_API_KEY=... table-finder-api
curl http://localhost:8000/api/health
curl http://localhost:8000/api/meta

# First commit and push. Confirm .env is NOT staged before committing.
git status
git commit -m "Prepare for Vercel + Railway deployment"
git branch -M main
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```

The repo can be private. Both Vercel and Railway can read private GitHub repos once you grant
access.

## 4. Deploy the backend on Railway

Deploy the backend first, because the front end needs its URL.

1. Sign in at <https://railway.com> with GitHub.
2. **New Project → Deploy from GitHub repo**, then choose the repo. Keep the root directory as
   `/`. Railway detects the `Dockerfile` (and `railway.json`, if added).
3. **Variables**: add these (all others keep their defaults from `config.py`):

   | Variable | Value | Notes |
   |---|---|---|
   | `GROQ_API_KEY` | your key from <https://console.groq.com/keys> | Mark it as sealed/secret |
   | `LLM_PROVIDER` | `groq` | `fake` gives an offline demo with no Groq calls |
   | `LLM_MODEL` | `openai/gpt-oss-120b` | Or `openai/gpt-oss-20b` if you hit free-tier rate limits |
   | `LOG_LEVEL` | `INFO` | |

   `DATA_PATH` is already set in the Dockerfile. Don't set `PORT`, because Railway provides it.
4. **Settings → Region**: pick the region closest to the users (Southeast Asia / Singapore for
   Bangalore).
5. **Settings → Networking → Generate Domain**. You get something like
   `https://table-finder-api-production.up.railway.app`. Copy it.
6. If you skipped `railway.json`, set **Settings → Deploy → Healthcheck Path** to `/api/health`.
7. Wait for the deploy to turn green, then run:

   ```bash
   curl https://<railway-domain>/api/health
   curl https://<railway-domain>/api/meta     # should list localities, cuisines, budgets
   ```

   `/api/health` returns 200 even when the data didn't load, so Railway's healthcheck won't
   catch that case. Check that the response says `"data_loaded": true`.
   A `503` with `data_not_ready` means the Parquet didn't make it into the image (see B1). A `503`
   with `invalid_configuration` means a bad variable. The response names the setting, never its
   value.

## 5. Deploy the front end on Vercel

1. Sign in at <https://vercel.com> with GitHub.
2. **Add New → Project**, then import the same repo.
3. **Root Directory: `web`**. Vercel detects Next.js. Leave the build and output settings at their
   defaults.
4. **Environment Variables** (Production and Preview):

   | Variable | Value |
   |---|---|
   | `TABLE_FINDER_API_URL` | `https://<railway-domain>` (no trailing slash needed; the code strips it) |

5. **Settings → Functions → Region**: choose Mumbai (`bom1`) or Singapore (`sin1`), close to the
   Railway region. Every search makes a Vercel → Railway hop, so keep the two near each other.
6. **Settings → Git → Ignored Build Step** (optional): `git diff --quiet HEAD^ HEAD -- .` . With
   this, backend-only commits don't rebuild the front end.
7. Deploy, then open the `*.vercel.app` URL.

## 6. Post-deploy verification

### 6.1 Smoke test

- [ ] The home page loads and the preference form shows localities and cuisines. This proves
      Vercel → Railway `/api/meta` works.
- [ ] A normal search (for example Indiranagar, North Indian, medium budget) returns 5 results
      with LLM explanations.
- [ ] A search that matches nothing shows the "no match" message, not an error.
- [ ] Repeating a search is instant, because the API caches results for 10 minutes.
- [ ] The browser dev tools Network tab shows calls only to the Vercel domain, never to Railway.

### 6.2 Failure behaviour

- [ ] In Railway, temporarily set `GROQ_API_KEY` to an invalid value and redeploy. Searches should
      still return results, using the fallback ranking. Then restore the key.
- [ ] Logs: Railway → Deployments → Logs shows JSON log lines (`api_*` events), and no API key
      appears in them.

### 6.3 Watch usage (first week)

- Railway → Usage: check RAM and CPU against the plan's credit. If it gets close, enable
  **Serverless** (the app sleeps when idle). Expect a few seconds of cold start on the first
  request after idle; `getMeta()` allows 10 s.
- Groq console: check request and token counts against the free-tier rate limits.

## 7. Ongoing workflow

| Change | What happens |
|---|---|
| Push to `main` touching `src/`, `data/processed/`, `pyproject.toml`, `Dockerfile` | Railway rebuilds and redeploys the API |
| Push to `main` touching `web/` | Vercel builds and deploys production |
| Push to another branch or open a PR | Vercel creates a preview URL (it uses the production API unless you point Preview's `TABLE_FINDER_API_URL` elsewhere) |
| Data refresh | Run `python scripts/build_data.py` locally, commit the new Parquet, push |

**Rollback:** both dashboards keep earlier deployments. Use Railway → Deployments → *Redeploy*
on an older one, or Vercel → Deployments → *Promote to Production*.

## 8. Known limitations and follow-ups

1. **The API is publicly reachable.** Vercel and Railway can't share a private network, so the
   Railway domain is open to the internet, including `/api/docs`. Anyone who finds it can call it
   and use your Groq quota. Follow-up: add a shared-secret header that Next.js sends (for example
   `X-Table-Finder-Key`), have FastAPI reject requests without it, and disable `/api/docs` in
   production.
2. **The user-facing error message shows a developer command.** When the API is down, the UI
   suggests `uvicorn zomato_reco.api:app --port 8000` (`UNREACHABLE` in
   `web/src/lib/server/backend.ts`). That's fine locally but confusing in production. Follow-up:
   hide `command` when `NODE_ENV === "production"`.
3. **Per-process cache.** The 10-minute result cache lives in memory. It resets on every redeploy
   or sleep, and it isn't shared if you ever run more than one replica. That's acceptable at this
   scale.
4. **Image size.** `streamlit` is a core dependency, so it gets installed in the API image even
   though the API doesn't use it. Follow-up: move it to an optional `[streamlit]` extra to shrink
   the image and speed up builds.
5. **Railway credit.** If the free credit runs out, the service stops. Options at that point:
   enable Serverless sleeping, move to Railway Hobby (paid), or move the same Dockerfile to
   another container host without changing any code.

## 9. Checklist

- [ ] `.gitignore` narrowed to `/data/raw/`; `restaurants.parquet` committed
- [ ] `Dockerfile`, `.dockerignore`, `railway.json` added at the repo root
- [ ] `maxDuration = 90` added to the recommendations route
- [ ] Tests, lint, `npm run build` and a local `docker run` all pass
- [ ] Pushed to GitHub (no `.env` in the repo)
- [ ] Railway: variables set, domain generated, `/api/health` and `/api/meta` respond
- [ ] Vercel: root `web`, `TABLE_FINDER_API_URL` set, region near Railway
- [ ] Smoke test and failure checks in section 6 passed
