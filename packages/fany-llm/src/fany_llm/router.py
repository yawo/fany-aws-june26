"""LLM router.

`get_client(category)` returns an OpenAI-compatible client configured from
`LLM_<CATEGORY>_OPENAI_*` env vars. `chat_complete(...)` is the one helper
services use to run a chat completion against the right model per category.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import time
from collections.abc import Iterable
from typing import Any

from fany_config import LLM_CATEGORIES, get_settings, is_azure_host
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    InternalServerError,
    OpenAI,
    RateLimitError,
)

from fany_llm.cost import record_call

log = logging.getLogger("fany_llm.router")

#: Re-exported so callers can avoid importing fany_config for the tuple.
CATEGORIES: tuple[str, ...] = LLM_CATEGORIES

_client_cache: dict[str, OpenAI] = {}


def get_client(category: str) -> OpenAI:
    """Return a cached OpenAI client for ``category``.

    Raises ValueError for unknown categories so misrouted calls fail loudly.
    """
    if category not in LLM_CATEGORIES:
        raise ValueError(f"Unknown LLM category {category!r}; expected one of {LLM_CATEGORIES}")
    if category not in _client_cache:
        settings = get_settings()
        cfg = settings.llm_category(category)
        # The OpenAI client sends Authorization: Bearer <key>. Azure AI
        # Foundry routes also accept (some require) the api-key header,
        # so send both on Azure hosts; harmless elsewhere is avoided by
        # only adding it there.
        extra_headers = {"api-key": cfg.api_key} if is_azure_host(cfg.base_url) else None
        _client_cache[category] = OpenAI(
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            default_headers=extra_headers,
        )
    return _client_cache[category]


#: Circuit breaker config (override via env vars)
LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD = int(
    os.environ.get("LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD", "5")
)
LLM_CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS = int(
    os.environ.get("LLM_CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS", "60")
)


class CircuitBreaker:
    """Thread-safe circuit breaker for a single LLM category.

    States:
        - CLOSED: Normal operation, requests flow through.
        - OPEN: Fail-fast mode, consecutive failures exceeded threshold.
        - HALF-OPEN: After reset timeout, allowing one probe request.

    Thread-safety: Uses asyncio.Lock for async context protection.
    """

    def __init__(
        self,
        failure_threshold: int = LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD,
        reset_timeout_seconds: int = LLM_CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS,
    ):
        self._failure_threshold = failure_threshold
        self._reset_timeout_seconds = reset_timeout_seconds
        self._consecutive_failures = 0
        self._last_failure_time: float | None = None
        self._lock = asyncio.Lock()

    @property
    def is_open(self) -> bool:
        """Check if the breaker is currently open (fail-fast mode)."""
        if self._consecutive_failures < self._failure_threshold:
            return False
        if self._last_failure_time is None:
            return False
        elapsed = time.monotonic() - self._last_failure_time
        if elapsed >= self._reset_timeout_seconds:
            return False
        return True

    def record_success(self) -> None:
        """Reset the breaker after a successful call."""
        self._consecutive_failures = 0
        self._last_failure_time = None

    def record_failure(self) -> None:
        """Increment failure count; trip the breaker if threshold exceeded."""
        self._consecutive_failures += 1
        self._last_failure_time = time.monotonic()

    async def acquire(self) -> bool:
        """Attempt to acquire the breaker. Returns False if open (fail-fast)."""
        async with self._lock:
            if not self.is_open:
                return True
            elapsed = time.monotonic() - (self._last_failure_time or 0)
            if elapsed >= self._reset_timeout_seconds:
                return True
            return False


_breakers: dict[str, CircuitBreaker] = {cat: CircuitBreaker() for cat in LLM_CATEGORIES}


def get_circuit_breaker(category: str) -> CircuitBreaker:
    """Get the circuit breaker for a category."""
    return _breakers[category]


class CircuitBreakerOpenError(Exception):
    """Raised when a call is rejected due to an open circuit breaker."""

    def __init__(self, category: str, reset_in_seconds: float):
        self.category = category
        self.reset_in_seconds = reset_in_seconds
        super().__init__(f"Circuit breaker open for {category}; retry in {reset_in_seconds:.1f}s")


#: FULL_REVIEW_1 D4: retry on transient LLM failures (429 + 5xx + connection
#: errors) so a single Deepseek/GLM 429 no longer kills a specialist run.
#: The resumable harness saves the *run*; this keeps a single call alive.
LLM_RETRY_MAX_ATTEMPTS = int(os.environ.get("LLM_RETRY_MAX_ATTEMPTS", "3"))
#: Base backoff (seconds) for the exponential retry (jitter added per attempt).
LLM_RETRY_BASE_BACKOFF = float(os.environ.get("LLM_RETRY_BASE_BACKOFF", "0.5"))
#: Max backoff (seconds) for a single retry sleep (caps the exponential growth).
LLM_RETRY_MAX_BACKOFF = float(os.environ.get("LLM_RETRY_MAX_BACKOFF", "8.0"))


def _is_retryable(exc: BaseException) -> bool:
    """Return True for transient failures worth retrying (D4).

    - ``RateLimitError`` (HTTP 429): retry after backoff.
    - ``InternalServerError`` + any other 5xx ``APIStatusError``: retry.
    - ``APIConnectionError`` / ``APITimeoutError``: retry (network blip).
    Non-retryable (4xx auth/validation/permission) re-raise immediately so the
    caller sees the real failure instead of masking it with retries.
    """
    if isinstance(exc, RateLimitError):
        return True
    if isinstance(exc, InternalServerError):
        return True
    if isinstance(exc, APIStatusError):
        # 5xx are retryable; 4xx are not (auth, validation, permission).
        return 500 <= exc.status_code < 600
    if isinstance(exc, APIConnectionError | APITimeoutError):
        return True
    return False


def _prefers_completion_tokens(model: str) -> bool:
    name = model.lower().rsplit("/", 1)[-1]
    return name.startswith(("gpt-5", "gpt-6", "o1", "o3", "o4"))


def _adapt_unsupported_param(kwargs: dict[str, Any], exc: BaseException) -> bool:
    """Adapt kwargs after a provider rejects a parameter/value.

    Handles, generically:
    - max_tokens <-> max_completion_tokens (unsupported_parameter)
    - temperature dropped (unsupported_value: reasoning models such as
      Azure gpt-6 only accept the default temperature 1; live probe
      2026-12-30 failed HTTP 400 on temperature=0.0)
    Returns True when kwargs changed and the call is worth one retry.
    """
    text = str(exc).lower()
    if "temperature" in kwargs and "temperature" in text and "unsupported" in text:
        kwargs.pop("temperature")
        return True
    if "max_completion_tokens" in kwargs and "max_completion_tokens" in text:
        kwargs["max_tokens"] = kwargs.pop("max_completion_tokens")
        return True
    if "max_tokens" in kwargs and "max_completion_tokens" in text:
        kwargs["max_completion_tokens"] = kwargs.pop("max_tokens")
        return True
    return False


def _retry_after(exc: BaseException) -> float | None:
    """Honour a ``Retry-After`` header on a 429/503 if present (seconds).

    The OpenAI SDK does not surface ``retry_after`` as an attribute; the header
    lives on ``exc.response.headers``. Read it defensively so any error shape
    (real SDK, test doubles) is handled.
    """
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    try:
        value = headers.get("retry-after") or headers.get("Retry-After")
    except Exception:
        return None
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _backoff_seconds(attempt: int, exc: BaseException) -> float:
    """Exponential backoff with jitter, capped + honouring Retry-After (D4)."""
    honoured = _retry_after(exc)
    if honoured is not None:
        return float(min(honoured, LLM_RETRY_MAX_BACKOFF))
    # attempt is 0-indexed for the *first* retry; 2^attempt * base.
    raw = LLM_RETRY_BASE_BACKOFF * (2**attempt)
    jitter = random.uniform(0, raw / 2)
    return float(min(raw + jitter, LLM_RETRY_MAX_BACKOFF))


def chat_complete(
    category: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.0,
    max_tokens: int | None = None,
    extra: dict[str, Any] | None = None,
    client: OpenAI | None = None,
) -> str:
    """Run a chat completion against the ``category`` model.

    Returns the assistant message content as a string. ``client`` is an
    optional override (used by tests to inject a mock client).

    The request is guaranteed to:
      - target ``LLM_<CATEGORY>_OPENAI_BASE_URL`` via the configured client
      - send ``Authorization: Bearer <LLM_<CATEGORY>_OPENAI_API_KEY>``
      - use ``LLM_<CATEGORY>_OPENAI_MODEL`` as the model name
      - retry transient failures (429 + 5xx + connection/timeout) with
        exponential backoff + jitter, honouring ``Retry-After``
        (FULL_REVIEW_1 D4); non-retryable errors propagate immediately.
      - fail fast when the circuit breaker for the category is open
        (LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD consecutive failures).
    """
    if category not in LLM_CATEGORIES:
        raise ValueError(f"Unknown LLM category {category!r}; expected one of {LLM_CATEGORIES}")
    breaker = get_circuit_breaker(category)

    if breaker.is_open:
        elapsed = time.monotonic() - (breaker._last_failure_time or 0)
        reset_in = LLM_CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS - elapsed
        log.warning(
            "Circuit breaker open for %s (failures: %d); failing fast",
            category,
            breaker._consecutive_failures,
        )
        raise CircuitBreakerOpenError(category, max(0.0, reset_in))

    active_client = client if client is not None else get_client(category)
    settings = get_settings()
    cfg = settings.llm_category(category)

    kwargs: dict[str, Any] = {
        "model": cfg.model,
        "messages": list(messages),
    }
    # Reasoning models (Azure Foundry, gpt-5/6, o-series) only accept the
    # default temperature; sending 0.0 is HTTP 400 unsupported_value.
    # Omit it there; the retry loop also drops it on rejection elsewhere.
    if not (is_azure_host(cfg.base_url) or _prefers_completion_tokens(cfg.model)):
        kwargs["temperature"] = temperature
    if max_tokens is not None:
        # Azure Foundry / newer OpenAI models (gpt-5/6, o-series) reject
        # max_tokens: "Unsupported parameter ... use max_completion_tokens"
        # (live probe 2026-12-30, gpt-6-luna). Send the new name there;
        # the retry loop below also swaps on unsupported_parameter so a
        # provider we misclassify self-heals in one extra call.
        if is_azure_host(cfg.base_url) or _prefers_completion_tokens(cfg.model):
            kwargs["max_completion_tokens"] = max_tokens
        else:
            kwargs["max_tokens"] = max_tokens
    if extra:
        kwargs.update(extra)

    last_exc: BaseException | None = None
    attempt = 0
    adaptations = 0
    while attempt < max(1, LLM_RETRY_MAX_ATTEMPTS):
        started = time.perf_counter()
        try:
            response = active_client.chat.completions.create(**kwargs)
        except Exception as exc:
            last_exc = exc
            if adaptations < 3 and _adapt_unsupported_param(kwargs, exc):
                adaptations += 1  # does not consume a retry attempt
                log.warning("LLM %s param rejected; retrying adapted", category)
                continue
            attempt += 1
            if not _is_retryable(exc) or attempt >= LLM_RETRY_MAX_ATTEMPTS:
                breaker.record_failure()
                log.warning(
                    "Circuit breaker failure recorded for %s (consecutive: %d/%d)",
                    category,
                    breaker._consecutive_failures,
                    LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD,
                )
                raise
            sleep_for = _backoff_seconds(attempt - 1, exc)
            log.warning(
                "LLM %s call failed (attempt %d/%d: %s); retrying in %.2fs",
                category,
                attempt,
                LLM_RETRY_MAX_ATTEMPTS,
                exc,
                sleep_for,
            )
            time.sleep(sleep_for)
            continue
        breaker.record_success()
        latency_ms = int((time.perf_counter() - started) * 1000)
        usage = getattr(response, "usage", None)
        record_call(
            category,
            input_tokens=_usage_tokens(usage, "prompt_tokens"),
            output_tokens=_usage_tokens(usage, "completion_tokens"),
            latency_ms=latency_ms,
            model=cfg.model,
        )
        choices: Iterable[Any] = response.choices
        first = next(iter(choices), None)
        if first is None or first.message is None or first.message.content is None:
            return ""
        return str(first.message.content)
    if last_exc is not None:
        breaker.record_failure()
        raise last_exc
    return ""


def _usage_tokens(usage: Any, attr: str) -> int:
    """Best-effort int extraction from an OpenAI-shaped ``usage`` object."""
    if usage is None:
        return 0
    try:
        return int(getattr(usage, attr, 0) or 0)
    except (TypeError, ValueError):
        return 0


def reset_client_cache() -> None:
    """Clear the cached clients. Used by tests that swap settings."""
    _client_cache.clear()


def reset_circuit_breakers() -> None:
    """Reset all circuit breakers. Used by tests."""
    for breaker in _breakers.values():
        breaker.record_success()
