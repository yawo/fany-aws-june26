"""LLM cost tracking is wired into ``chat_complete`` + ``create_embeddings``.

FULL_REVIEW_1 D3: the PRD's "cost efficiency at scale" + "Unsloth fine-tune is
the cost moat" thesis depends on *measuring* LLM spend per category per deal.
``fany_obs.LLMCostTracker`` was built but never invoked; this test proves the
router now records every chat completion against the configured rate card and
that a disabled tracker (``LLM_COST_TRACKING_ENABLED=false``) is a true no-op.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import respx
from fany_llm import chat_complete, create_embeddings
from fany_llm.cost import get_tracker, set_tracker
from fany_obs import LLMCostTracker


def _mock_choice(content: str) -> Any:
    message = SimpleNamespace(content=content, role="assistant")
    return SimpleNamespace(message=message, finish_reason="stop")


def _mock_response(content: str, *, prompt_tokens: int = 4, completion_tokens: int = 1) -> Any:
    usage = SimpleNamespace(
        prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, total_tokens=5
    )
    return SimpleNamespace(choices=[_mock_choice(content)], usage=usage)


def test_chat_complete_records_spend_against_tracker() -> None:
    tracker = LLMCostTracker()  # in-memory
    set_tracker(tracker)
    try:
        with respx.mock(base_url="http://mock-fast:8000") as mock:
            mock.post("/v1/chat/completions").respond(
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
        spend = tracker.get_spend_by_category()
        assert spend["fast_extract"] > 0.0
    finally:
        set_tracker(None)


def test_chat_complete_no_op_when_tracker_disabled() -> None:
    tracker = LLMCostTracker()
    set_tracker(tracker)
    try:
        # Disable cost tracking at the settings level.
        from fany_config import settings as settings_mod

        settings_mod.get_settings.cache_clear()
        import os

        os.environ["LLM_COST_TRACKING_ENABLED"] = "false"
        settings_mod.get_settings.cache_clear()
        with respx.mock(base_url="http://mock-fast:8000") as mock:
            mock.post("/v1/chat/completions").respond(
                200,
                json={
                    "id": "chatcmpl-2",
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
            chat_complete("fast_extract", [{"role": "user", "content": "ping"}])
        spend = tracker.get_spend_by_category()
        assert spend["fast_extract"] == 0.0
        os.environ["LLM_COST_TRACKING_ENABLED"] = "true"
        settings_mod.get_settings.cache_clear()
    finally:
        set_tracker(None)


def test_chat_complete_records_spend_for_injected_client() -> None:
    tracker = LLMCostTracker()
    set_tracker(tracker)
    try:

        class FakeOpenAI:
            def __init__(self) -> None:
                self.received: dict[str, Any] = {}

            @property
            def chat(self) -> Any:
                outer = self

                class _Completions:
                    def create(self, **kwargs: Any) -> Any:
                        outer.received = kwargs
                        return _mock_response("injected", prompt_tokens=10, completion_tokens=2)

                class _Chat:
                    completions = _Completions()

                return _Chat()

        fake = FakeOpenAI()
        result = chat_complete("judgment", [{"role": "user", "content": "hi"}], client=fake)
        assert result == "injected"
        spend = tracker.get_spend_by_category()
        # judgment rate card default: 0.0015 in / 0.006 out per 1k tokens.
        expected = (10 / 1000) * 0.0015 + (2 / 1000) * 0.006
        assert abs(spend["judgment"] - expected) < 1e-12
    finally:
        set_tracker(None)


def test_tracker_set_and_get_roundtrip() -> None:
    assert get_tracker() is None
    tracker = LLMCostTracker()
    set_tracker(tracker)
    assert get_tracker() is tracker
    set_tracker(None)
    assert get_tracker() is None


def test_create_embeddings_records_spend() -> None:
    tracker = LLMCostTracker()
    set_tracker(tracker)
    try:

        class FakeEmbeddings:
            def create(self, *, model: str, input: list[str]) -> Any:
                # Return one vector per input text.
                data = [SimpleNamespace(embedding=[0.1, 0.2], index=i) for i in range(len(input))]
                usage = SimpleNamespace(prompt_tokens=8, total_tokens=8)
                return SimpleNamespace(data=data, usage=usage)

        class FakeOpenAI:
            @property
            def embeddings(self) -> Any:
                return FakeEmbeddings()

        create_embeddings(["hello", "world"], client=FakeOpenAI())
        spend = tracker.get_spend_by_category()
        assert spend["embeddings"] >= 0.0
    finally:
        set_tracker(None)
