from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import respx
from fany_llm import chat_complete


def _mock_choice(content: str) -> Any:
    message = SimpleNamespace(content=content, role="assistant")
    return SimpleNamespace(message=message, finish_reason="stop")


def _mock_response(content: str) -> Any:
    return SimpleNamespace(choices=[_mock_choice(content)])


def test_chat_complete_hits_configured_base_url_and_key() -> None:
    settings_url = "http://mock-fast:8000/v1/chat/completions"
    with respx.mock(base_url="http://mock-fast:8000") as mock:
        route = mock.post("/v1/chat/completions").respond(
            200,
            json={
                "id": "chatcmpl-1",
                "object": "chat.completion",
                "created": 1,
                "model": "fast-mock",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "pong"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 4, "completion_tokens": 1, "total_tokens": 5},
            },
        )
        result = chat_complete("fast_extract", [{"role": "user", "content": "ping"}])
        assert result == "pong"
        assert route.called

        # Assert the request went to the configured base URL with the right key.
        last_request: httpx.Request = route.calls.last.request
        assert last_request.url == httpx.URL(settings_url)
        assert last_request.headers.get("Authorization") == "Bearer sk-fast-mock"
        body = last_request.read().decode()
        assert "fast-mock" in body
        assert "ping" in body


def test_chat_complete_unknown_category_raises() -> None:
    with pytest.raises(ValueError):
        chat_complete("bogus", [{"role": "user", "content": "hi"}])


def test_chat_complete_uses_injected_client() -> None:
    class _FakeClient:
        def __init__(self) -> None:
            self.received: dict[str, Any] = {}

        class _Chat:
            class _Completions:
                def __init__(self, outer: Any) -> None:
                    self.outer = outer

                def create(self, **kwargs: Any) -> Any:
                    self.outer.received = kwargs
                    return _mock_response("injected")

            completions = property(lambda self: self._Completions(self.outer))  # type: ignore[misc]

        chat = property(_Chat)  # type: ignore[misc]

    # Build a fake OpenAI-shaped object manually for clarity.
    class FakeOpenAI:
        def __init__(self) -> None:
            self.received: dict[str, Any] = {}

        @property
        def chat(self) -> Any:
            outer = self

            class _Completions:
                def create(self, **kwargs: Any) -> Any:
                    outer.received = kwargs
                    return _mock_response("injected")

            class _Chat:
                completions = _Completions()

            return _Chat()

    fake = FakeOpenAI()
    result = chat_complete(
        "judgment",
        [{"role": "user", "content": "hi"}],
        temperature=0.2,
        max_tokens=10,
        client=fake,  # type: ignore[arg-type]
    )
    assert result == "injected"
    assert fake.received["model"] == "judgment-mock"
    assert fake.received["temperature"] == 0.2
    assert fake.received["max_tokens"] == 10


def test_max_tokens_swaps_on_unsupported_parameter(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []

    class _Completions:
        def create(self, **kwargs: Any) -> Any:
            calls.append(dict(kwargs))
            if "max_tokens" in kwargs:
                raise Exception(
                    "Unsupported parameter: 'max_tokens' is not supported "
                    "with this model. Use 'max_completion_tokens' instead."
                )
            return _mock_response("pong")

    class _Chat:
        completions = _Completions()

    class FakeOpenAI:
        chat = _Chat()

    out = chat_complete(
        "judgment", [{"role": "user", "content": "hi"}], max_tokens=10, client=FakeOpenAI()
    )  # type: ignore[arg-type]
    assert out == "pong"
    assert "max_tokens" in calls[0]
    assert calls[1]["max_completion_tokens"] == 10


def test_temperature_dropped_on_unsupported_value(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []

    class _Completions:
        def create(self, **kwargs: Any) -> Any:
            calls.append(dict(kwargs))
            if "temperature" in kwargs:
                raise Exception(
                    "Unsupported value: 'temperature' does not support 0.0 "
                    "with this model. Only the default (1) value is supported."
                )
            return _mock_response("pong")

    class _Chat:
        completions = _Completions()

    class FakeOpenAI:
        chat = _Chat()

    out = chat_complete("judgment", [{"role": "user", "content": "hi"}], client=FakeOpenAI())  # type: ignore[arg-type]
    assert out == "pong"
    assert calls[0]["temperature"] == 0.0
    assert "temperature" not in calls[1]
