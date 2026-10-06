# Branding service (AGENTS_19): custom branding, custom domains (DNS + TLS),
# and email templates for white-label deployments. Hermetic by default
# (in-memory branding store + hermetic logo store + hermetic ACME client) when
# BRANDING_DATABASE_URL / BRANDING_ASSETS_STORAGE / ACME_ACCOUNT_KEY_PATH are
# unset. Not exposed to the browser directly; the portal BFF proxies branding
# flows through /bff/branding/* while internal services call /settings/* directly.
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
COPY deferred/branding ./deferred/branding

RUN uv sync --no-dev --package fany-branding

ENV BRANDING_PORT=8097

CMD ["uv", "run", "uvicorn", "fany_branding.api.app:app", "--host", "0.0.0.0", "--port", "8097"]
