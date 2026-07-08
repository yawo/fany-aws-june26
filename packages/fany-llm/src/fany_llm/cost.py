"""LLM cost tracking integration (FULL_REVIEW_1 D3).

Wires :class:`fany_obs.LLMCostTracker` into :func:`fany_llm.chat_complete` +
:func:`fany_llm.create_embeddings` so every LLM call records its spend against
the configured rate card. Hermetic by default: when
``LLM_COST_TRACKING_ENABLED=false`` (or no tracker is set) the call is a no-op,
so the hermetic test suite never touches the tracker.

The tracker is a module-level singleton so every service that imports
``fany_llm`` shares one in-process tracker (matching the single Prometheus
registry in ``fany_obs``). Services that want a postgres-backed tracker mount
it via :func:`set_tracker` at startup (after building the engine).
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fany_obs import LLMCostTracker

log = logging.getLogger("fany_llm.cost")

_tracker: LLMCostTracker | None = None
_lock = threading.Lock()


@dataclass(frozen=True)
class RunCostContext:
    """Attribution for the LLM spend of the currently-executing run (AGENTS_28).

    Set once per run by the agents harness (:func:`bind_run`); read by
    :func:`record_call` so every LLM call — specialist, output, graph, Q&A —
    is tagged with the deal it belongs to. Without this the cost tracker knows
    only *category*, so gross margin per deal is unmeasurable.
    """

    run_id: str | None = None
    deal_id: str | None = None
    org_id: str | None = None
    product: str | None = None  # 'screening' | 'full' | ... (the priced line)


_run_ctx: ContextVar[RunCostContext] = ContextVar(
    "fany_llm_run_ctx", default=RunCostContext()
)


def current_run_context() -> RunCostContext:
    """The attribution in effect for the current context (empty by default)."""
    return _run_ctx.get()


@contextlib.contextmanager
def bind_run(
    *,
    run_id: str | None = None,
    deal_id: str | None = None,
    org_id: str | None = None,
    product: str | None = None,
) -> Iterator[None]:
    """Tag every LLM call made inside the block with this run's attribution.

    ContextVar-scoped, so it is safe across the harness's threads/tasks and
    resets cleanly on exit — no leakage between runs.
    """
    token = _run_ctx.set(
        RunCostContext(run_id=run_id, deal_id=deal_id, org_id=org_id, product=product)
    )
    try:
        yield
    finally:
        _run_ctx.reset(token)


def get_tracker() -> LLMCostTracker | None:
    """Return the process-wide tracker, or ``None`` when not configured."""
    return _tracker


def set_tracker(tracker: LLMCostTracker | None) -> None:
    """Set the process-wide tracker.

    Services call this at startup with a postgres-backed tracker (when
    ``LLM_COST_TRACKING_ENABLED=true`` and a DB engine is available). Passing
    ``None`` disables cost tracking for the process (hermetic tests).
    """
    global _tracker
    with _lock:
        _tracker = tracker


def record_call(
    category: str,
    *,
    input_tokens: int,
    output_tokens: int,
    latency_ms: int,
    model: str | None,
) -> None:
    """Record one LLM call against the tracker (no-op when disabled/unset).

    Guards against: (a) no tracker set, (b) ``LLM_COST_TRACKING_ENABLED=false``,
    (c) an unknown category (the tracker validates against ``LLM_CATEGORIES``;
    embeddings is a valid category so embedding calls are tracked too),
    (d) any tracker-side error (a cost-tracking failure must never crash the
    LLM call itself — the call's result is the user-facing value).
    """
    if _tracker is None:
        return
    try:
        from fany_config import get_settings

        if not get_settings().llm_cost_tracking_enabled:
            return
    except Exception:  # pragma: no cover - settings must be loadable in-prod
        return
    ctx = _run_ctx.get()
    try:
        _tracker.record(
            category,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            model=model,
            run_id=ctx.run_id,
            deal_id=ctx.deal_id,
            org_id=ctx.org_id,
            product=ctx.product,
        )
    except Exception as exc:
        log.warning("LLM cost record failed for %s: %s", category, exc)


def _usage_tokens(usage: Any, attr: str) -> int:
    """Best-effort int extraction from an OpenAI-shaped ``usage`` object."""
    if usage is None:
        return 0
    try:
        return int(getattr(usage, attr, 0) or 0)
    except (TypeError, ValueError):
        return 0


__all__ = [
    "RunCostContext",
    "bind_run",
    "current_run_context",
    "get_tracker",
    "record_call",
    "set_tracker",
]
