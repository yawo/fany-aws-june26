"""Damodaran refresh job: arq-scheduler cron that re-fetches + versions datasets.

PRD (AGENTS_07): "arq-scheduler job (cron from ``DAMODARAN_REFRESH_CRON``, default
monthly) that re-fetches Damodaran datasets, detects changes via checksum, and
creates new versioned snapshots. Writes refresh audit event."

Uses the arq-scheduler container from AGENTS_00. The job is registered here
and exported so the AGENTS_00 arq worker can import it; envs:
``DAMODARAN_REFRESH_CRON`` (default ``0 0 1 * *`` = monthly), ``DAMODARAN_URL``,
``DAMODARAN_TIMEOUT``, ``ARQ_SCHEDULER_ENABLED``.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from fany_models.assumptions import AuditBus, NullAuditBus
from fany_models.damodaran_loader import DamodaranLoader

log = logging.getLogger("fany_models.damodaran_refresh")


def parse_cron(expr: str) -> tuple[int, set[int], set[int], set[int], set[int]]:
    """Parse a 5-field cron expression (used by the arq scheduler config).

    Returns (minute, hours, days_of_month, months, days_of_week). Supports
    ``*``, single ints, comma-lists, and ``*/n`` step. Validates at parse time
    so a malformed schedule fails fast at boot (AGENTS_00 success criterion).
    """
    fields = expr.strip().split()
    if len(fields) != 5:
        raise ValueError(f"cron expression must have 5 fields: {expr!r}")

    def _parse(field: str, lo: int, hi: int) -> set[int]:
        out: set[int] = set()
        for part in field.split(","):
            if part == "*":
                out.update(range(lo, hi + 1))
            elif part.startswith("*/"):
                step = int(part[2:])
                out.update(range(lo, hi + 1, step))
            else:
                val = int(part)
                if not (lo <= val <= hi):
                    raise ValueError(f"cron field {part!r} out of range [{lo},{hi}]")
                out.add(val)
        return out

    minute = min(_parse(fields[0], 0, 59))
    hours = _parse(fields[1], 0, 23)
    days = _parse(fields[2], 1, 31)
    months = _parse(fields[3], 1, 12)
    dows = _parse(fields[4], 0, 6)
    return minute, hours, days, months, dows


def refresh_datasets(
    loader: DamodaranLoader | None = None,
    *,
    audit_bus: AuditBus | None = None,
) -> dict[str, Any]:
    """Re-fetch Damodaran datasets, version a snapshot, emit an audit event.

    Returns a summary dict (``version``, ``changed``, ``used_fixtures``,
    ``files``). The audit event records the refresh outcome so AGENTS_08 can
    prove the market-data inputs are versioned (PRD success criterion).
    """
    bus: AuditBus = audit_bus or NullAuditBus()
    loader = loader or DamodaranLoader()
    snapshot, changed = loader.refresh()
    manifest = snapshot.manifest
    summary = {
        "version": snapshot.version,
        "changed": changed,
        "used_fixtures": manifest.get("used_fixtures", False),
        "files": {
            name: {"sha256": meta.get("sha256"), "bytes": meta.get("bytes")}
            for name, meta in manifest.get("files", {}).items()
        },
    }
    bus.publish(
        {
            "event": "damodaran.refresh",
            "version": snapshot.version,
            "changed": changed,
            "used_fixtures": summary["used_fixtures"],
            "files": summary["files"],
            "actor": "fany-models:damodaran_refresh",
        }
    )
    log.info("damodaran refresh complete: version=%s changed=%s", snapshot.version, changed)
    return summary


# --------------------------------------------------------------------------- arq


class _RedisAuditBus:
    """Publishes audit events to the fany:audit Redis stream."""

    def __init__(self, redis_url: str) -> None:
        import redis

        self._r = redis.from_url(redis_url)  # type: ignore[no-untyped-call]

    def publish(self, event: dict[str, Any]) -> None:
        import json

        self._r.xadd("fany:audit", {"payload": json.dumps(event)})


async def arq_refresh(ctx: dict[str, Any]) -> dict[str, Any]:
    """arq entrypoint for the scheduled Damodaran refresh job."""
    redis_url = os.environ.get("REDIS_URL", "")
    bus: AuditBus
    if redis_url:
        try:
            bus = _RedisAuditBus(redis_url)
        except Exception:
            bus = NullAuditBus()
    else:
        bus = NullAuditBus()
    return refresh_datasets(audit_bus=bus)


def arq_cron_jobs() -> list[Any]:
    """Build the arq cron job list from ``DAMODARAN_REFRESH_CRON``.

    Validates the cron expression at call time so a malformed schedule fails
    fast (AGENTS_00 arq scheduler success criterion). Returns a list suitable
    for inclusion in an arq ``WorkerSettings.cron_jobs``.
    """
    from arq.cron import cron

    expr = os.environ.get("DAMODARAN_REFRESH_CRON", "0 0 1 * *")
    fields = parse_cron(expr)  # validates
    minute, hours, days, months, dows = fields
    return [
        cron(
            arq_refresh,
            minute=minute,
            hour=hours,
            day=days,
            month=months,
            weekday=dows,
        )
    ]


__all__ = ["arq_cron_jobs", "arq_refresh", "parse_cron", "refresh_datasets"]
