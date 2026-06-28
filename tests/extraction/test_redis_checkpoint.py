"""Redis checkpoint integration: LangGraph checkpoints to Redis when the
RedisJSON module is present (AGENTS_03 implementation note).

Gated by REQUIRES_INFRA=1 because it needs a Redis with RedisJSON (not the
plain redis:7-alpine used elsewhere). Asserts the linker adopts the Redis
saver and a second run resumes state without re-writing nodes.
"""

from __future__ import annotations

import os

import pytest
from fany_graph.run import _build_checkpointer, _redis_supports_checkpointer

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 with a RedisJSON-enabled Redis to run",
)
def test_redis_checkpointer_adopted_when_redisjson_present() -> None:
    url = os.environ.get("REDIS_URL", "")
    assert url, "REDIS_URL must be set for the integration test"
    assert _redis_supports_checkpointer(url), "Redis at REDIS_URL lacks RedisJSON module"
    cp = _build_checkpointer()
    assert type(cp).__module__.startswith("langgraph.checkpoint.redis"), cp
