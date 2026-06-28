"""LLM router.

`get_client(category)` returns an OpenAI-compatible client configured from
`LLM_<CATEGORY>_OPENAI_*` env vars. `chat_complete(...)` is the one helper
services use to run a chat completion against the right model per category.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from fany_config import LLM_CATEGORIES, get_settings
from openai import OpenAI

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
        _client_cache[category] = OpenAI(
            base_url=cfg.base_url,
            api_key=cfg.api_key,
        )
    return _client_cache[category]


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
    """
    if category not in LLM_CATEGORIES:
        raise ValueError(f"Unknown LLM category {category!r}; expected one of {LLM_CATEGORIES}")
    active_client = client if client is not None else get_client(category)
    settings = get_settings()
    cfg = settings.llm_category(category)

    kwargs: dict[str, Any] = {
        "model": cfg.model,
        "messages": list(messages),
        "temperature": temperature,
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    if extra:
        kwargs.update(extra)

    response = active_client.chat.completions.create(**kwargs)
    # Guard against empty/None choices for type-safety.
    choices: Iterable[Any] = response.choices
    first = next(iter(choices), None)
    if first is None or first.message is None or first.message.content is None:
        return ""
    return str(first.message.content)


def reset_client_cache() -> None:
    """Clear the cached clients. Used by tests that swap settings."""
    _client_cache.clear()
