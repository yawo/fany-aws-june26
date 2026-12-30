"""Minimal arq worker with cron-scheduled jobs.

v1 scheduler: stays connected to redis, runs registered functions, and
executes cron-scheduled tasks. AGENTS_03/AGENTS_08 register real tasks
against this queue. The cron config parses at boot so a malformed schedule
fails fast.
"""
from __future__ import annotations

import os
import sys
from typing import Any

from arq.connections import RedisSettings
from arq.cron import cron

REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")


def parse_redis_settings(url: str) -> RedisSettings:
    """Parse a redis:// URL into arq RedisSettings (validates at boot)."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    return RedisSettings(
        host=parsed.hostname or "redis",
        port=parsed.port or 6379,
        password=parsed.password,
        database=int(parsed.path.lstrip("/") or 0),
    )


async def ping(ctx: dict) -> str:
    """Trivial task used to prove the scheduler accepts and runs jobs."""
    return "pong"


async def scheduled_health_check(ctx: dict) -> str:
    """Cron-scheduled task: prove cron config parses and a job runs on schedule."""
    return "scheduled-pong"


async def rules_consume_feedback_loop(ctx: dict) -> str:
    """Drain the ``fany:feedback`` Redis stream into the rules store.

    FULL_REVIEW_1 E3: the feedback loop is the PRD Moat 2 compounding mechanism.
    AGENTS_08 publishes ``feedback.received`` to ``fany:feedback``; this task
    constructs the rules ``RedisFeedbackConsumer`` (lazily, so a missing
    Redis at boot is non-fatal — arq only runs registered functions) and calls
    ``poll_once`` once. arq's cron scheduler runs this every minute so the
    loop drains even when the rules service's own lifespan loop is not running
    (e.g. a rules container restart mid-deal). Idempotent: each message is
    ``xack``-ed by the consumer.
    """
    try:
        from fany_config import get_settings
        from fany_rules.consumer import build_feedback_consumer
        from fany_rules.runner import RulesRunner
        from fany_rules.store import build_store
    except Exception:  # pragma: no cover - import guard for the arq container
        return "skipped-import-unavailable"
    try:
        settings = get_settings()
        store = build_store(dsn=settings.postgres_dsn)
        runner = RulesRunner(store=store)
        consumer = build_feedback_consumer(runner, redis_url=settings.redis_url)
        consumer.poll_once()
        store.close()
    except Exception as exc:  # pragma: no cover - a cron job must never crash arq
        print(f"rules_consume_feedback_loop failed: {exc}", flush=True)
        return f"error:{exc}"
    return "ok"


async def audit_consume_bus_loop(ctx: dict) -> str:
    """Drain the ``fany:audit`` Redis stream into the audit store.

    FULL_REVIEW_1 E3 (audit side): the audit trail must stay current with the
    ``fany:audit`` stream, not just when an operator POSTs ``/audit/bus/poll``.
    This cron task constructs the ``AuditBusConsumer`` and calls ``poll_once``
    so a restart of the audit service's lifespan loop does not lose events.
    """
    try:
        from fany_audit.bus import AuditBusConsumer
        from fany_audit.store import build_store as build_audit_store
        from fany_config import get_settings
    except Exception:  # pragma: no cover - import guard for the arq container
        return "skipped-import-unavailable"
    try:
        settings = get_settings()
        store = build_audit_store(dsn=settings.postgres_dsn)
        consumer = AuditBusConsumer(store, redis_url=settings.redis_url)
        consumer.poll_once()
        store.close()
    except Exception as exc:  # pragma: no cover - a cron job must never crash arq
        print(f"audit_consume_bus_loop failed: {exc}", flush=True)
        return f"error:{exc}"
    return "ok"


def _cron_jobs() -> list:
    """Build the cron job list. Calling this validates the cron config at boot."""
    return [
        cron(scheduled_health_check, minute={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55}),
        # FULL_REVIEW_1 E3: drain feedback + audit streams every minute so the
        # compounding loop stays closed even when a service's own lifespan loop
        # is not running (cron is the backstop; the lifespan loop is the primary).
        cron(rules_consume_feedback_loop, second={0, 15, 30, 45}),
        cron(audit_consume_bus_loop, second={5, 20, 35, 50}),
        # FULL_REVIEW_1 A2: drain run.finished -> credit debit every 15s so a
        # completed deal debits one credit even when the billing service's own
        # lifespan loop is not running (cron is the backstop).
        cron(billing_consume_deal_completions_loop, second={10, 25, 40, 55}),
        # FULL_REVIEW_1 E2: daily SEC comment-letter corpus ingestion so the
        # practitioner-grade rule library grows toward the PRD's ~500 target
        # without an operator trigger. Idempotent (re-running upserts drafts).
        cron(ingest_sec_batch, hour=3, minute=15),
        # FULL_REVIEW_1 F1: monthly Damodaran refresh so the WACC inputs
        # (risk-free rates, ERP, betas) stay defensible. Falls back to fixtures
        # when there is no egress (CI). Schedule: 1st of month 02:30 UTC.
        cron(damodaran_refresh, day=1, hour=2, minute=30),
    ]


async def damodaran_refresh(ctx: dict) -> dict[str, Any]:
    """arq task: re-fetch + version Damodaran datasets (FULL_REVIEW_1 F1).

    The PRD mandates "intellectually defensible" WACC inputs; the snapshot in
    the repo is fixture-scale (``used_fixtures=true``). The refresh job
    (``fany_models.damodaran_refresh.arq_refresh``) was built but never wired
    into the arq worker's cron list, so the snapshot was never refreshed
    against the public Damodaran URLs. This wrapper registers the job so the
    monthly cron re-fetches real risk-free rates + ERP + betas. Best-effort +
    import-guarded so a missing models package in the arq container never
    crashes the worker; falls back to fixtures when there is no egress (CI).
    """
    try:
        from fany_models.damodaran_refresh import refresh_datasets
    except Exception:  # pragma: no cover - import guard for the arq container
        return {"version": None, "changed": False, "used_fixtures": True, "errors": ["import-unavailable"]}
    return refresh_datasets()


async def ingest_sec_batch(ctx: dict) -> dict[str, Any]:
    """arq task: ingest the on-disk SEC comment-letter corpus as draft rule candidates.

    FULL_REVIEW_1 E2: the SEC parser (``fany_rules.sec_esma.parse_sec_letter``)
    was built but never run against a corpus (``data/rules/sec/`` was empty).
    This task parses every ``*.txt`` letter under ``data/rules/sec/`` into
    ``status=draft`` candidates with provenance and upserts them into the rule
    store (idempotent). Best-effort + import-guarded so a missing rules
    package in the arq container never crashes the worker.
    """
    try:
        from fany_rules.sec_ingest import ingest_sec_corpus
    except Exception:  # pragma: no cover - import guard for the arq container
        return {"letters": 0, "candidates": 0, "stored": 0, "errors": ["import-unavailable"]}
    return ingest_sec_corpus()


async def billing_consume_deal_completions_loop(ctx: dict) -> str:
    """Drain ``fany:audit`` for ``run.finished`` -> debit one credit per deal.

    FULL_REVIEW_1 A2: the per-deal engagement billing loop. The agents harness
    publishes ``run.finished`` (status=completed) to ``fany:audit``; this task
    constructs the billing ``RedisDealCompletionConsumer`` (lazily, so a
    missing Redis at boot is non-fatal) and calls ``poll_once`` so a completed
    deal debits one credit against the org's ``deal_credits_remaining`` even
    when the billing service's own lifespan loop is not running. Idempotent:
    each message is ``xack``-ed + the consumer dedupes by ``run_id``.
    """
    try:
        from fany_billing.deal_completion import build_deal_completion_consumer
        from fany_billing.services import CreditService
        from fany_billing.storage import build_store
        from fany_config import get_settings
    except Exception:  # pragma: no cover - import guard for the arq container
        return "skipped-import-unavailable"
    try:
        settings = get_settings()
        store = build_store(dsn=os.environ.get("BILLING_DATABASE_URL", ""))
        credits = CreditService(store)
        consumer = build_deal_completion_consumer(
            credits, store, redis_url=settings.redis_url
        )
        consumer.poll_once()
        store.close()
    except Exception as exc:  # pragma: no cover - a cron job must never crash arq
        print(f"billing_consume_deal_completions_loop failed: {exc}", flush=True)
        return f"error:{exc}"
    return "ok"


async def ingestion_extract_document(ctx: dict, *, document_ulid: str, deal_id: str) -> str:
    """arq task: extract a stored document (FULL_REVIEW_1 B2).

    Enqueued by ``POST /documents`` when ``ASYNC_EXTRACTION=1`` so Docling
    extraction runs off the request path. Best-effort import guard so a
    missing ingestion package in the arq container does not crash the worker.
    """
    try:
        from fany_ingestion.tasks import extract_document
    except Exception:  # pragma: no cover - import guard for the arq container
        return "skipped-import-unavailable"
    return await extract_document(ctx, document_ulid=document_ulid, deal_id=deal_id)


class WorkerSettings:
    """arq worker settings — cron_jobs prove the scheduler parses cron config.

    The feedback + audit consumer loops (FULL_REVIEW_1 E3) + the ingestion
    extraction task (FULL_REVIEW_1 B2) are registered as functions
    (enqueueable on demand); the consumer loops are also cron jobs (backstop).
    """

    functions = [
        ping,
        scheduled_health_check,
        rules_consume_feedback_loop,
        audit_consume_bus_loop,
        billing_consume_deal_completions_loop,
        ingestion_extract_document,
        ingest_sec_batch,
        damodaran_refresh,
    ]
    redis_settings = parse_redis_settings(REDIS_URL)
    cron_jobs = _cron_jobs()
    # Docling extraction is heavy: cap concurrency (arq default 10
    # would thrash/OOM the worker) and allow long documents
    # (arq default job_timeout is 300s).
    max_jobs = int(os.environ.get("INGESTION_WORKER_CONCURRENCY", "2"))
    job_timeout = int(os.environ.get("INGESTION_JOB_TIMEOUT_SECONDS", "900"))


if __name__ == "__main__":
    # Validate cron parsing, then hand off to arq's worker CLI entrypoint.
    jobs = _cron_jobs()
    print(f"arq cron config parsed OK ({len(jobs)} cron job(s))", flush=True)
    from arq import run_worker

    run_worker(WorkerSettings)  # type: ignore[arg-type]
    sys.exit(0)
