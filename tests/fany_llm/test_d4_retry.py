"""LLM router retry/backoff (FULL_REVIEW_1 D4).

The PRD "well-architected: reliable" mandate is unmet on the LLM boundary if a
single 429/5xx kills a specialist run. ``chat_complete`` now retries transient
failures (429 + 5xx + connection/timeout) with exponential backoff + jitter,
honouring ``Retry-After``, and re-raises non-retryable (4xx auth/validation)
errors immediately so the caller sees the real failure.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fany_llm import chat_complete
from fany_llm.router import (
    LLM_RETRY_BASE_BACKOFF,
    LLM_RETRY_MAX_ATTEMPTS,
    _is_retryable,
)
from openai import (
    APIConnectionError,
    AuthenticationError,
    InternalServerError,
    RateLimitError,
)


def _make_response(status_code: int, headers: dict[str, str] | None = None) -> httpx.Response:
    """Build a real httpx.Response so the OpenAI error constructors accept it."""
    request = httpx.Request("POST", "http://mock-fast:8000/v1/chat/completions")
    return httpx.Response(status_code=status_code, request=request, headers=headers or {})


def _ok_response(content: str = "pong") -> Any:
    message = SimpleNamespace(content=content, role="assistant")
    choice = SimpleNamespace(message=message, finish_reason="stop")
    usage = SimpleNamespace(prompt_tokens=4, completion_tokens=1, total_tokens=5)
    return SimpleNamespace(choices=[choice], usage=usage)


class _FlakyClient:
    """OpenAI-shaped client that fails N times then succeeds."""

    def __init__(self, failures: list[BaseException]) -> None:
        self._failures = list(failures)
        self.calls = 0

    @property
    def chat(self) -> Any:
        outer = self

        class _Completions:
            def create(self, **kwargs: Any) -> Any:
                outer.calls += 1
                if outer._failures:
                    raise outer._failures.pop(0)
                return _ok_response("recovered")

        class _Chat:
            completions = _Completions()

        return _Chat()


def test_retries_rate_limit_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    # Force the retry sleeps to be instant so the test is fast.
    monkeypatch.setattr("fany_llm.router.time.sleep", lambda _s: None)
    err = RateLimitError("slow down", response=_make_response(429), body=None)
    client = _FlakyClient([err])
    result = chat_complete("fast_extract", [{"role": "user", "content": "hi"}], client=client)
    assert result == "recovered"
    # 1 failure + 1 success = 2 attempts, within the retry budget.
    assert client.calls == 2


def test_retries_5xx_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("fany_llm.router.time.sleep", lambda _s: None)
    err = InternalServerError("boom", response=_make_response(503), body=None)
    client = _FlakyClient([err, err])
    result = chat_complete("judgment", [{"role": "user", "content": "hi"}], client=client)
    assert result == "recovered"
    assert client.calls == 3


def test_retries_connection_error_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("fany_llm.router.time.sleep", lambda _s: None)
    request = httpx.Request("POST", "http://mock-fast:8000/v1/chat/completions")
    err = APIConnectionError(request=request)
    client = _FlakyClient([err])
    result = chat_complete("fast_extract", [{"role": "user", "content": "hi"}], client=client)
    assert result == "recovered"


def test_non_retryable_auth_error_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("fany_llm.router.time.sleep", lambda _s: None)
    err = AuthenticationError("bad key", response=_make_response(401), body=None)
    client = _FlakyClient([err])
    with pytest.raises(AuthenticationError):
        chat_complete("fast_extract", [{"role": "user", "content": "hi"}], client=client)
    # A 4xx must not be retried: exactly one attempt.
    assert client.calls == 1


def test_retries_exhausted_re_raises_last_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("fany_llm.router.time.sleep", lambda _s: None)
    # More 429s than attempts: every attempt fails; the last error re-raises.
    errs = [
        RateLimitError("slow", response=_make_response(429), body=None)
        for _ in range(LLM_RETRY_MAX_ATTEMPTS + 1)
    ]
    client = _FlakyClient(errs)
    with pytest.raises(RateLimitError):
        chat_complete("fast_extract", [{"role": "user", "content": "hi"}], client=client)
    assert client.calls == LLM_RETRY_MAX_ATTEMPTS


def test_retry_after_header_is_honoured(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("fany_llm.router.time.sleep", lambda s: sleeps.append(s))
    # Retry-After: 0 (seconds) -> backoff honoured over the exponential default.
    err = RateLimitError(
        "slow down", response=_make_response(429, headers={"retry-after": "0"}), body=None
    )
    client = _FlakyClient([err])
    result = chat_complete("fast_extract", [{"role": "user", "content": "hi"}], client=client)
    assert result == "recovered"
    assert sleeps, "Retry-After should have produced one backoff sleep"
    assert sleeps[0] <= LLM_RETRY_BASE_BACKOFF  # honoured, not the exponential default


def test_is_retryable_classification() -> None:
    assert _is_retryable(RateLimitError("429", response=_make_response(429), body=None))
    assert _is_retryable(InternalServerError("500", response=_make_response(500), body=None))
    request = httpx.Request("POST", "http://mock-fast:8000/v1/chat/completions")
    assert _is_retryable(APIConnectionError(request=request))
    # 4xx auth is NOT retryable.
    assert not _is_retryable(AuthenticationError("401", response=_make_response(401), body=None))
