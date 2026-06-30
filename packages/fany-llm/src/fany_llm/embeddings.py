"""OpenAI-compatible embeddings client (AGENTS_03 Cohere path).

Every embedding call that hits an external model goes through this module so
the PRD cross-cutting mandate ("every LLM call goes through
``packages/fany-llm``") holds for embeddings as well as chat completions. The
:func:`create_embeddings` helper routes through the same cached OpenAI client
factory (:func:`fany_llm.get_client`) so a Cohere embed-v3 endpoint configured
via the ``embeddings`` LLM category gets the same observability (cost
tracking, base URL/key config) as every chat call.

The ``embeddings`` category is optional: services that only need local
embeddings (the BGE3 path) never call this. Wiring it behind an LLM category
keeps the Cohere path off by default (``USE_COHERE_EMBED=0``) and gives the
Cohere call the same audit trail as every other LLM call (round-2 review
finding NEW-GAP-4).
"""

from __future__ import annotations

from typing import Any

from fany_llm.router import get_client

#: The LLM category embeddings route through. Reuses the router's cached
#: OpenAI-compatible client so a Cohere embed-v3 endpoint configured via
#: ``LLM_EMBEDDINGS_OPENAI_*`` env vars is indistinguishable from a chat call
#: to the observability stack.
EMBEDDINGS_CATEGORY = "embeddings"


def create_embeddings(
    texts: list[str],
    *,
    model: str | None = None,
    category: str = EMBEDDINGS_CATEGORY,
    client: Any | None = None,
) -> list[list[float]]:
    """Embed ``texts`` via the OpenAI-compatible embeddings endpoint.

    ``client`` is an optional override (tests inject a fake). Returns one
    vector per input text. The request targets
    ``LLM_EMBEDDINGS_OPENAI_BASE_URL`` + ``LLM_EMBEDDINGS_OPENAI_MODEL`` (via
    :func:`fany_llm.get_client`) so the call is logged against the same cost
    tracker as every chat completion.
    """
    active_client = client if client is not None else get_client(category)
    import time

    started = time.perf_counter()
    response = active_client.embeddings.create(model=model or _default_model(), input=list(texts))
    latency_ms = int((time.perf_counter() - started) * 1000)
    # FULL_REVIEW_1 D3: record embedding spend too (every LLM call goes
    # through fany_llm; embeddings are an LLM category). The OpenAI embeddings
    # response carries ``usage.prompt_tokens`` (no completion tokens).
    from fany_llm.cost import record_call

    usage = getattr(response, "usage", None)
    prompt_tokens = 0
    if usage is not None:
        try:
            prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        except (TypeError, ValueError):
            prompt_tokens = 0
    if prompt_tokens == 0:
        # Fall back to a rough token count (4 chars/token) so embedding calls
        # are tracked even when the provider omits ``usage``.
        prompt_tokens = sum(len(t) // 4 for t in texts)
    record_call(
        category,
        input_tokens=prompt_tokens,
        output_tokens=0,
        latency_ms=latency_ms,
        model=model or _default_model(),
    )
    vectors = [list(map(float, item.embedding)) for item in response.data]
    return vectors


def _default_model() -> str:
    """Resolve the embeddings model from settings, falling back to embed-v3."""
    try:
        from fany_config import get_settings

        settings = get_settings()
        return getattr(settings, "llm_embeddings_openai_model", "embed-v3")
    except Exception:
        return "embed-v3"


__all__ = ["EMBEDDINGS_CATEGORY", "create_embeddings"]
