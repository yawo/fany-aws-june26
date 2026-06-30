"""Lifespan background poller for the audit service (AGENTS_08).

Closes FULL_REVIEW_1 E3 (audit side): ``AuditBusConsumer.poll_once`` must run
for the lifetime of the audit app so the append-only ``audit_events`` store
stays current with the ``fany:audit`` Redis stream, not just when an operator
POSTs ``/audit/bus/poll``. Mirrors ``fany_rules.loop``; the loop is a no-op
when the consumer is a ``NullAuditBusConsumer`` (hermetic tests).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

log = logging.getLogger("fany_audit.loop")

#: Poll interval for the audit-bus loop (seconds). Matches the rules feedback
#: loop so the two consumers drain in lockstep.
POLL_INTERVAL_SECONDS = 5.0


def build_lifespan(*, feedback_consumer: Any, poll_interval: float = POLL_INTERVAL_SECONDS) -> Any:
    """Return a FastAPI lifespan that runs the audit-bus consumer loop.

    ``feedback_consumer`` is the consumer to poll (named for symmetry with the
    rules loop; for the audit service it is an ``AuditBusConsumer`` or a
    deferred resolver wrapping one). The loop calls ``poll_once`` every
    ``poll_interval`` seconds until the app shuts down.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        stop = asyncio.Event()
        task = asyncio.create_task(_poll_loop(feedback_consumer, poll_interval, stop))
        try:
            yield
        finally:
            stop.set()
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    return lifespan


async def _poll_loop(consumer: Any, interval: float, stop: asyncio.Event) -> None:
    """Call ``consumer.poll_once`` every ``interval`` until ``stop`` is set."""
    while not stop.is_set():
        try:
            consumer.poll_once()
        except Exception as exc:
            log.warning("audit-bus consumer poll failed: %s", exc)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            pass


__all__ = ["POLL_INTERVAL_SECONDS", "build_lifespan"]
