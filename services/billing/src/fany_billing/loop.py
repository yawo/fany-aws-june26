"""Lifespan background poller for the billing service (FULL_REVIEW_1 A2).

Closes the per-deal engagement billing loop: the :class:`DealCompletionConsumer`
must run for the lifetime of the billing app so ``run.finished`` events debit
one credit per completed deal without an operator trigger. Mirrors
``fany_rules.loop`` / ``fany_audit.loop``; the loop is a no-op when the
consumer is a :class:`NullDealCompletionConsumer` (hermetic tests / dev).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

log = logging.getLogger("fany_billing.loop")

#: Poll interval for the deal-completion loop (seconds). Matches the rules
#: feedback loop so billing debits lockstep with the rules compounding loop.
POLL_INTERVAL_SECONDS = 5.0


def build_lifespan(*, consumer: Any, poll_interval: float = POLL_INTERVAL_SECONDS) -> Any:
    """Return a FastAPI lifespan that runs the deal-completion consumer loop.

    ``consumer`` is the :class:`DealCompletionConsumer` to poll (a
    :class:`NullDealCompletionConsumer` in hermetic tests). The loop calls
    ``poll_once`` every ``poll_interval`` seconds until the app shuts down.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        stop = asyncio.Event()
        task = asyncio.create_task(_poll_loop(consumer, poll_interval, stop))
        try:
            yield
        finally:
            stop.set()
            try:
                await asyncio.wait_for(task, timeout=poll_interval + 1.0)
            except TimeoutError:
                task.cancel()

    return lifespan


async def _poll_loop(consumer: Any, interval: float, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            consumer.poll_once()
        except Exception as exc:  # pragma: no cover - a poller must never crash the app
            log.warning("deal-completion poll failed: %s", exc)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            continue


__all__ = ["POLL_INTERVAL_SECONDS", "build_lifespan"]
