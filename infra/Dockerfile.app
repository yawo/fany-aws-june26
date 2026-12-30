# syntax=docker/dockerfile:1.7-labs
# The Fany app (REVIEW_OPUS_OCT H2): every deployed service in one process.
# infra/app_main.py serves each service on a loopback port (one event loop per
# service) and the portal BFF on :8089, the only published port.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# The X/GL libraries are for opencv (pulled in by Docling's RapidOCR): without
# them Docling failed to import and every upload silently fell back to pypdf,
# so no tables, no statements, no figures.
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential curl ca-certificates \
      libgl1 libglib2.0-0t64 libsm6 libice6 libx11-6 libxext6 libxcb1 \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

WORKDIR /app

# Third-party dependencies first, from the lockfile and the members'
# pyproject files only: this (large: Docling, torch) layer stays cached when
# only source code changes.
COPY pyproject.toml uv.lock* README.md ./
COPY --parents packages/*/pyproject.toml services/*/pyproject.toml deferred/*/pyproject.toml ./
RUN uv sync --frozen --no-dev --all-extras --all-packages --no-install-workspace

COPY packages ./packages
COPY services ./services
COPY deferred ./deferred
COPY data/ifrs ./data/ifrs
COPY data/rules ./data/rules
COPY data/datasets/damodaran/fixtures ./data/datasets/damodaran/fixtures
COPY infra/ ./infra/
COPY demo/ ./demo/

RUN uv sync --frozen --no-dev --all-extras --all-packages \
 && .venv/bin/python -c "import cv2, docling.document_converter"

# LangGraph checkpoints for resumable linker + agent runs.
RUN mkdir -p /data/checkpoints

ENV PORTAL_PORT=8089 \
    FANY_IFRS_DATA_ROOT=/app/data/ifrs \
    FANY_RULES_DATA_ROOT=/app/data/rules \
    FANY_DAMODARAN_DATA_ROOT=/app/data/datasets/damodaran \
    FANY_AGENTS_CHECKPOINT_DIR=/data/checkpoints

EXPOSE 8089
CMD ["uv", "run", "--no-sync", "python", "infra/app_main.py"]
