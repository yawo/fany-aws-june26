"""Per-IP rate limiting for auth endpoints (SEC-2).

Uses Redis sliding window when AUTH_REDIS_URL is set (production).
Falls back to in-process memory for dev/test.
"""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

_WINDOW = 60
_MAX_ATTEMPTS = int(os.environ.get("AUTH_RATE_LIMIT", "5"))
_ENABLED = os.environ.get("AUTH_RATE_LIMIT_ENABLED", "1") == "1"
_REDIS_URL = os.environ.get("AUTH_REDIS_URL", "")

_redis = None


def _get_redis():
    global _redis
    if _redis is None and _REDIS_URL:
        import redis

        _redis = redis.from_url(_REDIS_URL, decode_responses=True)
    return _redis


# ponytail: in-memory fallback for dev/test, Redis for prod multi-instance
_hits: dict[str, deque[float]] = defaultdict(deque)


def reset() -> None:
    _hits.clear()


async def rate_limit(request: Request) -> None:
    """FastAPI dependency — raises 429 if IP exceeds threshold."""
    if not _ENABLED:
        return
    ip = request.client.host if request.client else "unknown"

    r = _get_redis()
    if r is not None:
        key = f"rl:auth:{ip}"
        pipe = r.pipeline()
        now = time.time()
        pipe.zremrangebyscore(key, 0, now - _WINDOW)
        pipe.zadd(key, {str(now): now})
        pipe.zcard(key)
        pipe.expire(key, _WINDOW)
        _, _, count, _ = pipe.execute()
        if count > _MAX_ATTEMPTS:
            raise HTTPException(status_code=429, detail="too many requests")
    else:
        now = time.monotonic()
        q = _hits[ip]
        while q and now - q[0] > _WINDOW:
            q.popleft()
        if len(q) >= _MAX_ATTEMPTS:
            raise HTTPException(status_code=429, detail="too many requests")
        q.append(now)
