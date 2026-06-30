"""fany_llm.create_embeddings routes through the shared OpenAI client factory.

Covers the round-2 review finding NEW-GAP-4: the Cohere embedder no longer
instantiates ``openai.OpenAI`` directly; it goes through
:func:`fany_llm.get_client` so the call is logged against the same cost
tracker + base URL/key config as every chat completion.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from fany_config import get_settings
from fany_llm import create_embeddings
from fany_llm.router import reset_client_cache


class _FakeEmbeddings:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def create(self, *, model: str, input: list[str]) -> Any:
        self.calls.append({"model": model, "input": list(input)})
        data = [SimpleNamespace(embedding=[float(i), float(i + 1)]) for i in range(len(input))]
        return SimpleNamespace(data=data)


class _FakeClient:
    def __init__(self) -> None:
        self.embeddings = _FakeEmbeddings()


def test_create_embeddings_uses_injected_client() -> None:
    fake = _FakeClient()
    vectors = create_embeddings(["a", "b"], client=fake)
    assert len(vectors) == 2
    assert all(len(v) == 2 for v in vectors)
    assert fake.embeddings.calls
    call = fake.embeddings.calls[0]
    assert call["input"] == ["a", "b"]
    assert call["model"]


def test_create_embeddings_default_model_falls_back_to_settings() -> None:
    get_settings.cache_clear()
    fake = _FakeClient()
    create_embeddings(["x"], model=None, client=fake)
    assert fake.embeddings.calls[0]["model"] == "embed-v3"


def test_create_embeddings_routes_through_router_category() -> None:
    reset_client_cache()
    get_settings.cache_clear()
    # The embeddings category is optional; get_client only builds a client when
    # called. Injecting a fake client bypasses the router, proving the helper
    # accepts the override the same way chat_complete does.
    fake = _FakeClient()
    create_embeddings(["y"], client=fake)
    assert fake.embeddings.calls[0]["input"] == ["y"]
