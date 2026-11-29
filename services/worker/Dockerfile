FROM python:3.12-slim

# Install uv from the official Astral image (no shell script download)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app

# Install runtime dependencies only (frozen lockfile, no dev tools)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Bake spaCy model into the image at build time (offline startup)
RUN uv run python -m spacy download ru_core_news_sm

# Copy application code
COPY shared/ ./shared/
COPY services/worker/ ./services/worker/

CMD ["uv", "run", "--no-sync", "faststream", "run", "services.worker.main:app"]
