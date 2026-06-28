"""LangGraph checkpointer for resumable harness runs (AGENTS_05).

Mirrors AGENTS_03's checkpointer strategy: Redis (with RedisJSON) in
production, SQLite in hermetic dev/CI. A killed run resumes from the last
checkpoint without re-dispatching specialists that already produced an
AgentResult (resumability success criterion).
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from typing import Any

log = logging.getLogger("fany_agents.harness")


def _redis_supports_checkpointer(url: str) -> bool:
    """Probe whether the Redis at ``url`` supports LangGraph checkpointing.

    ``langgraph-checkpoint-redis`` requires RedisJSON + RediSearch modules
    (``JSON.SET`` / ``FT.*``). The dev ``redis:7-alpine`` container and
    FalkorDB both speak RESP but lack RedisJSON, so we probe with a throwaway
    ``JSON.SET`` before adopting the RedisSaver (otherwise it would construct
    lazily and fail mid-``put``).
    """
    try:
        import redis
    except ImportError:  # pragma: no cover - redis is a workspace dep
        return False
    try:
        client = redis.Redis.from_url(url, decode_responses=True)
        probe_key = f"fany:probe:{os.getpid()}:{int(time.time() * 1000)}"
        json_client: Any = client.json()  # type: ignore[no-untyped-call]
        json_client.set(probe_key, "$", {"ok": True})
        client.delete(probe_key)
        client.close()
        return True
    except Exception as exc:  # noqa: BLE001 - any failure -> sqlite fallback
        log.debug("redis checkpoint probe failed (%s); using sqlite fallback", exc)
        return False


def build_checkpointer(redis_url: str | None = None) -> Any:
    """Build a LangGraph checkpointer for resumable router runs.

    Redis in production (shares deer-flow harness state); SQLite in hermetic
    dev/CI when Redis is not configured or lacks the RedisJSON module.
    """
    url = redis_url or os.environ.get("REDIS_URL", "") or os.environ.get("FANY_REDIS_URL", "")
    if url and _redis_supports_checkpointer(url):
        try:
            from langgraph.checkpoint.redis import RedisSaver

            return RedisSaver(redis_url=url)
        except Exception as exc:  # noqa: BLE001 - fall back to sqlite
            log.warning("Redis checkpoint unavailable (%s); using sqlite fallback", exc)
    return build_sqlite_checkpointer()


def build_sqlite_checkpointer(path: str | None = None) -> Any:
    """Build a LangGraph SqliteSaver (hermetic dev/CI)."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    if path is None:
        checkpoint_dir = os.environ.get("FANY_AGENTS_CHECKPOINT_DIR", "")
        if checkpoint_dir:
            os.makedirs(checkpoint_dir, exist_ok=True)
            path = os.path.join(checkpoint_dir, "fany-agents.sqlite")
        else:
            path = ":memory:"
    conn = sqlite3.connect(path, check_same_thread=False)
    return SqliteSaver(conn)


__all__ = ["build_checkpointer", "build_sqlite_checkpointer"]
