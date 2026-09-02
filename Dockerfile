FROM node:22-bookworm-slim AS dashboard-build
WORKDIR /app/dashboard
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci
COPY dashboard/ ./
RUN npm run build

FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    API_HOST=0.0.0.0 \
    API_PORT=8787 \
    API_RELOAD=0 \
    API_DOCS_ENABLED=0 \
    CRAWL_SCHEDULE_ENABLED=0 \
    UA_NEWS_SCHEDULE_ENABLED=0 \
    PURGE_TAGS_ON_STARTUP=0 \
    GAME_INTEL_DB=/data/game_intel.db

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium

COPY api/ api/
COPY crawler/ crawler/
COPY db/ db/
COPY game_intel_mcp/ game_intel_mcp/
COPY scripts/ scripts/
COPY --from=dashboard-build /app/dashboard/dist /app/dashboard/dist

RUN mkdir -p /data

VOLUME ["/data"]

EXPOSE 8787

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8787/api/health/live || exit 1

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8787", "--workers", "1"]
