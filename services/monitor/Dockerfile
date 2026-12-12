FROM python:3.12-slim

# Install uv from the official Astral image (no shell script download)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app

# Install runtime dependencies only (frozen lockfile, no dev tools)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Copy application code
COPY shared/ ./shared/
COPY services/monitor/ ./services/monitor/

CMD ["uv", "run", "--no-sync", "uvicorn", "services.monitor.main:app", "--host", "0.0.0.0", "--port", "8000"]
