# FastAPI backend image for Railway (docs/deployment-plan.md, section 3.2).
#   docker build -t table-finder-api .
#   docker run --rm -p 8000:8000 -e GROQ_API_KEY=... table-finder-api
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_PATH=/app/data/processed/restaurants.parquet

WORKDIR /app

# Only what the API needs. pyproject's readme must exist or the install fails (B2).
# Editable install keeps config.PROJECT_ROOT at /app (B3).
COPY pyproject.toml ./
COPY docs/problemStatement.md docs/problemStatement.md
COPY src/ src/
RUN pip install -e .

COPY data/processed/restaurants.parquet data/processed/restaurants.parquet

# Railway injects PORT; 8000 is the default for a local `docker run` (B4).
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn zomato_reco.api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
