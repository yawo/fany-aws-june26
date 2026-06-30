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

import logging
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fany_obs import LLMCostTracker

log = logging.getLogger("fany_llm.cost")

_tracker: LLMCostTracker | None = None
_lock = threading.Lock()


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
    try:
        _tracker.record(
            category,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            model=model,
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


__all__ = ["get_tracker", "record_call", "set_tracker"]
