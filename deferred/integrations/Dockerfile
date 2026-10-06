# Integrations service (AGENTS_18): webhook notifications, data room
# connectors, and API key management for external integrations. Hermetic by
# default (in-memory integrations store + mock data room providers) when
# INTEGRATIONS_DATABASE_URL is unset. Not exposed to the browser directly; the
# portal BFF proxies integration flows through /bff/integrations/* while
# internal services call /settings/* + /api/v1/* directly.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

WORKDIR /app

COPY pyproject.toml uv.lock* ./
COPY packages ./packages
COPY deferred/integrations ./deferred/integrations

RUN uv sync --no-dev --package fany-integrations

ENV INTEGRATIONS_PORT=8096

CMD ["uv", "run", "uvicorn", "fany_integrations.api.app:app", "--host", "0.0.0.0", "--port", "8096"]
