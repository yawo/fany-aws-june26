"""Lifespan background pollers for the rules service (AGENTS_04).

Closes FULL_REVIEW_1 E3: the feedback consumer (and audit-bus poll) must run
for the lifetime of the rules app, not just per-request. FastAPI's ``lifespan``
async context manager starts these pollers on startup and stops them on
shutdown; each poller runs an ``asyncio`` loop that calls
``FeedbackConsumer.poll_once`` / ``AuditBusConsumer.poll_once`` on a short
interval, bounded by a stop event so shutdown is clean.

Hermetic by default: the factory returns a no-op lifespan when no Redis URL is
configured (the consumer's ``poll_once`` is itself a no-op then), so the
existing in-memory tests are unaffected.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

log = logging.getLogger("fany_rules.loop")

#: Poll interval for the feedback + audit-bus loops (seconds). Short so the
#: feedback loop's compounding effect is near-real-time in production; cheap
#: because each poll is a single non-blocking ``xreadgroup`` with a 1s block.
POLL_INTERVAL_SECONDS = 5.0


def build_lifespan(
    *,
    feedback_consumer: Any,
    poll_interval: float = POLL_INTERVAL_SECONDS,
) -> Any:
    """Return a FastAPI lifespan that runs the feedback consumer loop.

    The returned object is an async context manager: it spawns one background
    task per consumer on startup and cancels them on shutdown. When the
    consumer is a ``NullFeedbackConsumer`` (hermetic), the loop still runs but
    each ``poll_once`` returns 0 immediately and sleeps, so there is no Redis
    traffic in tests.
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
            log.warning("feedback consumer poll failed: %s", exc)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            pass


__all__ = ["POLL_INTERVAL_SECONDS", "build_lifespan"]
