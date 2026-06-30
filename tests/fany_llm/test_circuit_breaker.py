"""Circuit-breaker unit tests (FULL_REVIEW_3 M1).

The circuit-breaker logic was untested despite being production-critical. These
tests verify:
- Breaker trips after N consecutive failures
- Breaker resets after T seconds
- CircuitBreakerOpenError is raised when breaker is open
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fany_llm import chat_complete
from fany_llm.router import (
    CircuitBreaker,
    CircuitBreakerOpenError,
    get_circuit_breaker,
    reset_circuit_breakers,
)


def _make_response(status_code: int) -> httpx.Response:
    request = httpx.Request("POST", "http://mock:8000/v1/chat/completions")
    return httpx.Response(status_code=status_code, request=request)


def _ok_response(content: str = "ok") -> Any:
    message = SimpleNamespace(content=content, role="assistant")
    choice = SimpleNamespace(message=message, finish_reason="stop")
    usage = SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2)
    return SimpleNamespace(choices=[choice], usage=usage)


class _FailingClient:
    """OpenAI-shaped client that always fails."""

    def __init__(self, exc: BaseException) -> None:
        self._exc = exc

    @property
    def chat(self) -> Any:
        outer = self

        class _Completions:
            def create(self, **kwargs: Any) -> Any:
                raise outer._exc

        class _Chat:
            completions = _Completions()

        return _Chat()


class _SucceedingClient:
    """OpenAI-shaped client that always succeeds."""

    @property
    def chat(self) -> Any:
        class _Completions:
            def create(self, **kwargs: Any) -> Any:
                return _ok_response("success")

        class _Chat:
            completions = _Completions()

        return _Chat()


class TestCircuitBreakerUnit:
    """Unit tests for CircuitBreaker class."""

    def test_breaker_starts_closed(self) -> None:
        breaker = CircuitBreaker(failure_threshold=3, reset_timeout_seconds=60)
        assert not breaker.is_open
        assert breaker._consecutive_failures == 0

    def test_breaker_trips_after_threshold_failures(self) -> None:
        breaker = CircuitBreaker(failure_threshold=3, reset_timeout_seconds=60)
        breaker.record_failure()
        assert not breaker.is_open
        breaker.record_failure()
        assert not breaker.is_open
        breaker.record_failure()
        assert breaker.is_open

    def test_breaker_resets_on_success(self) -> None:
        breaker = CircuitBreaker(failure_threshold=2, reset_timeout_seconds=60)
        breaker.record_failure()
        breaker.record_failure()
        assert breaker.is_open
        breaker.record_success()
        assert not breaker.is_open
        assert breaker._consecutive_failures == 0

    def test_breaker_opens_after_threshold(self) -> None:
        breaker = CircuitBreaker(failure_threshold=2, reset_timeout_seconds=60)
        breaker.record_failure()
        breaker.record_failure()
        assert breaker.is_open

    def test_breaker_resets_after_timeout(self) -> None:
        breaker = CircuitBreaker(failure_threshold=2, reset_timeout_seconds=0.1)
        breaker.record_failure()
        breaker.record_failure()
        assert breaker.is_open
        time.sleep(0.15)
        assert not breaker.is_open


class TestCircuitBreakerIntegration:
    """Integration tests with chat_complete."""

    def setup_method(self) -> None:
        reset_circuit_breakers()

    def teardown_method(self) -> None:
        reset_circuit_breakers()

    def test_circuit_breaker_trips_on_consecutive_failures(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from openai import InternalServerError

        monkeypatch.setattr("fany_llm.router.time.sleep", lambda _s: None)
        breaker = get_circuit_breaker("fast_extract")
        reset_circuit_breakers()

        exc = InternalServerError("boom", response=_make_response(500), body=None)
        client = _FailingClient(exc)

        for _ in range(5):
            with pytest.raises(InternalServerError):
                chat_complete("fast_extract", [{"role": "user", "content": "hi"}], client=client)

        assert breaker.is_open

    def test_circuit_breaker_raises_open_error_when_open(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:

        monkeypatch.setattr("fany_llm.router.time.sleep", lambda _s: None)
        breaker = get_circuit_breaker("judgment")
        reset_circuit_breakers()

        for _ in range(5):
            breaker.record_failure()

        assert breaker.is_open

        with pytest.raises(CircuitBreakerOpenError) as exc_info:
            chat_complete("judgment", [{"role": "user", "content": "hi"}])

        assert exc_info.value.category == "judgment"
        assert "Circuit breaker open" in str(exc_info.value)

    def test_circuit_breaker_resets_on_success(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from openai import InternalServerError

        monkeypatch.setattr("fany_llm.router.time.sleep", lambda _s: None)
        breaker = get_circuit_breaker("critical_flag")
        reset_circuit_breakers()

        exc = InternalServerError("boom", response=_make_response(500), body=None)
        failing_client = _FailingClient(exc)

        for _ in range(5):
            with pytest.raises(InternalServerError):
                chat_complete(
                    "critical_flag", [{"role": "user", "content": "hi"}], client=failing_client
                )

        assert breaker.is_open

        breaker.record_success()
        assert not breaker.is_open

        success_client = _SucceedingClient()
        result = chat_complete(
            "critical_flag", [{"role": "user", "content": "hi"}], client=success_client
        )
        assert result == "success"

    def test_each_category_has_independent_breaker(self) -> None:
        reset_circuit_breakers()
        b1 = get_circuit_breaker("fast_extract")
        b2 = get_circuit_breaker("judgment")
        b3 = get_circuit_breaker("critical_flag")

        b1.record_failure()
        b1.record_failure()
        b1.record_failure()
        b1.record_failure()
        b1.record_failure()

        assert b1.is_open
        assert not b2.is_open
        assert not b3.is_open
