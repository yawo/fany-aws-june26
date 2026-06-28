"""fany-llm: OpenAI-compatible multi-LLM client factory + router.

Every LLM call in the platform goes through this package (PRD cross-cutting
mandate). No service instantiates an OpenAI client directly.
"""

from __future__ import annotations

from fany_llm.router import chat_complete, get_client

__all__ = ["chat_complete", "get_client"]
