"""Minimal arq worker with cron-scheduled jobs.

v1 scheduler: stays connected to redis, runs registered functions, and
executes cron-scheduled tasks. AGENTS_03/AGENTS_08 register real tasks
against this queue. The cron config parses at boot so a malformed schedule
fails fast.
"""
from __future__ import annotations

import os
import sys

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


def _cron_jobs() -> list:
    """Build the cron job list. Calling this validates the cron config at boot."""
    return [cron(scheduled_health_check, minute={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55})]


class WorkerSettings:
    """arq worker settings — cron_jobs prove the scheduler parses cron config."""

    functions = [ping, scheduled_health_check]
    redis_settings = parse_redis_settings(REDIS_URL)
    cron_jobs = _cron_jobs()


if __name__ == "__main__":
    # Validate cron parsing, then hand off to arq's worker CLI entrypoint.
    jobs = _cron_jobs()
    print(f"arq cron config parsed OK ({len(jobs)} cron job(s))", flush=True)
    from arq import run_worker

    run_worker(WorkerSettings)  # type: ignore[arg-type]
    sys.exit(0)
