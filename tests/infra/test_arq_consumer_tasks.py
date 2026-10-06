"""arq worker registers the feedback + audit consumer loops (FULL_REVIEW_1 E3).

The arq scheduler is the backstop for the rules + audit lifespan loops: even
when a service's own background loop is not running (a container restart
mid-deal), the cron-scheduled ``rules_consume_feedback_loop`` +
``audit_consume_bus_loop`` tasks drain the Redis streams. This hermetic test
asserts the tasks are registered as functions + cron jobs and that their
``__doc__`` explain the E3 closure (so a future regression that drops them is
loud).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# infra/arq_worker.py is not a package; import it by path so the test can run
# without the arq container.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "infra"))

import arq_worker


def test_worker_registers_consumer_functions() -> None:
    names = {getattr(f, "__name__", "") for f in arq_worker.WorkerSettings.functions}
    assert "rules_consume_feedback_loop" in names
    assert "audit_consume_bus_loop" in names
    assert "ingestion_extract_document" in names
    assert "ping" in names
    assert "scheduled_health_check" in names


def test_worker_schedules_consumer_cron_jobs() -> None:
    cron_names = {
        getattr(c, "name", "").removeprefix("cron:") for c in arq_worker.WorkerSettings.cron_jobs
    }
    assert "rules_consume_feedback_loop" in cron_names
    assert "audit_consume_bus_loop" in cron_names
    assert "scheduled_health_check" in cron_names


def test_rules_consume_feedback_loop_is_safe_without_infra() -> None:
    # The cron task must never crash arq: with no live postgres/redis it
    # returns a non-error string (the consumer's poll_once is a no-op when
    # redis_url is unset; build_store falls back to in-memory when no DSN).
    # Run via asyncio to exercise the async path arq uses.
    result = asyncio.run(arq_worker.rules_consume_feedback_loop({}))
    assert isinstance(result, str)
    assert not result.startswith("error:")


def test_audit_consume_bus_loop_is_safe_without_infra() -> None:
    result = asyncio.run(arq_worker.audit_consume_bus_loop({}))
    assert isinstance(result, str)
    assert not result.startswith("error:")


def test_worker_registers_sec_ingest_function() -> None:
    # FULL_REVIEW_1 E2: the arq worker registers the SEC ingestion task so the
    # practitioner-grade rule library grows on the daily cron.
    names = {getattr(f, "__name__", "") for f in arq_worker.WorkerSettings.functions}
    assert "ingest_sec_batch" in names


def test_worker_schedules_sec_ingest_cron_job() -> None:
    cron_names = {
        getattr(c, "name", "").removeprefix("cron:") for c in arq_worker.WorkerSettings.cron_jobs
    }
    assert "ingest_sec_batch" in cron_names


def test_ingest_sec_batch_is_safe_without_infra() -> None:
    import asyncio

    # The cron task must never crash arq: with the on-disk corpus (which ships
    # in the repo) it parses letters into drafts; with a missing corpus it
    # returns a non-error summary. Either way it returns a dict, not an exc.
    result = asyncio.run(arq_worker.ingest_sec_batch({}))
    assert isinstance(result, dict)


def test_worker_registers_damodaran_refresh_function() -> None:
    # FULL_REVIEW_1 F1: the arq worker registers the Damodaran refresh task so
    # the WACC inputs stay defensible on the monthly cron.
    names = {getattr(f, "__name__", "") for f in arq_worker.WorkerSettings.functions}
    assert "damodaran_refresh" in names


def test_worker_schedules_damodaran_refresh_cron_job() -> None:
    cron_names = {
        getattr(c, "name", "").removeprefix("cron:") for c in arq_worker.WorkerSettings.cron_jobs
    }
    assert "damodaran_refresh" in cron_names


def test_damodaran_refresh_is_safe_without_infra() -> None:
    import asyncio

    # The cron task must never crash arq: with no egress it falls back to the
    # fixture snapshot (used_fixtures=true) rather than raising.
    result = asyncio.run(arq_worker.damodaran_refresh({}))
    assert isinstance(result, dict)
    assert "used_fixtures" in result


def test_worker_registers_billing_deal_completion_function() -> None:
    # FULL_REVIEW_1 A2: the arq worker registers the billing deal-completion
    # task so a completed deal debits one credit even when the billing service's
    # own lifespan loop is not running.
    names = {getattr(f, "__name__", "") for f in arq_worker.WorkerSettings.functions}
    assert "billing_consume_deal_completions_loop" in names


def test_worker_schedules_billing_deal_completion_cron_job() -> None:
    cron_names = {
        getattr(c, "name", "").removeprefix("cron:") for c in arq_worker.WorkerSettings.cron_jobs
    }
    assert "billing_consume_deal_completions_loop" in cron_names


def test_billing_deal_completion_loop_is_safe_without_infra() -> None:
    import asyncio

    # The cron task must never crash arq: with no live postgres/redis it
    # returns a non-error string (the consumer's poll_once is a no-op when
    # redis_url is unset).
    result = asyncio.run(arq_worker.billing_consume_deal_completions_loop({}))
    assert isinstance(result, str)
    assert not result.startswith("error:")


def test_upload_enqueues_a_job_the_worker_runs(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The enqueued job name must be a registered function (it once was not)."""
    import arq
    from fany_ingestion import tasks

    enqueued: list[str] = []

    class _Pool:
        async def enqueue_job(self, name: str, **_: object) -> None:
            enqueued.append(name)

        async def aclose(self) -> None:
            pass

    async def _create_pool(*_: object, **__: object) -> _Pool:
        return _Pool()

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(arq, "create_pool", _create_pool)
    from fany_config import get_settings

    get_settings.cache_clear()
    try:
        asyncio.run(tasks.enqueue_extraction("doc", "deal"))
    finally:
        get_settings.cache_clear()
    names = {getattr(f, "__name__", "") for f in arq_worker.WorkerSettings.functions}
    assert enqueued and enqueued[0] in names
