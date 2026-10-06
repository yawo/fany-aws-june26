# Teams service (AGENTS_17): team management with sub-organizations, team
# leads, granular permissions, and deal assignment. Hermetic by default
# (in-memory teams store) when TEAMS_DATABASE_URL is unset. Not exposed to the
# browser directly; the portal BFF proxies team flows through /bff/teams/*
# while internal services call /teams/* directly.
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
COPY deferred/teams ./deferred/teams

RUN uv sync --no-dev --package fany-teams

ENV TEAMS_PORT=8095

CMD ["uv", "run", "uvicorn", "fany_teams.api.app:app", "--host", "0.0.0.0", "--port", "8095"]
