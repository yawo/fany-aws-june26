"""fany-llm: OpenAI-compatible multi-LLM client factory + router.

Every LLM call in the platform goes through this package (PRD cross-cutting
mandate). No service instantiates an OpenAI client directly.
"""

from __future__ import annotations

from fany_llm.cost import (
    RunCostContext,
    bind_run,
    current_run_context,
    get_tracker,
    record_call,
    set_tracker,
)
from fany_llm.decision import (
    DecisionAnswer,
    DecisionError,
    DecisionNotConfiguredError,
    DecisionQuestion,
    DecisionResult,
    decide,
)
from fany_llm.embeddings import EMBEDDINGS_CATEGORY, create_embeddings
from fany_llm.router import chat_complete, get_client

__all__ = [
    "EMBEDDINGS_CATEGORY",
    "DecisionAnswer",
    "DecisionError",
    "DecisionNotConfiguredError",
    "DecisionQuestion",
    "DecisionResult",
    "decide",
    "RunCostContext",
    "bind_run",
    "chat_complete",
    "create_embeddings",
    "current_run_context",
    "get_client",
    "get_tracker",
    "record_call",
    "set_tracker",
]
