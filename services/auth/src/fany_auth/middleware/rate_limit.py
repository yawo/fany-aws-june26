"""Per-IP and per-account rate limiting for auth endpoints (SEC-2).

Uses Redis sliding window when AUTH_REDIS_URL is set (production).
Falls back to in-process memory for dev/test.

Per-account lockout (S2): after AUTH_ACCOUNT_LOCKOUT_THRESHOLD failed attempts
the account is locked for AUTH_ACCOUNT_LOCKOUT_MINUTES. Unlock via admin or
wait for expiry.
"""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from typing import Any

from fastapi import HTTPException, Request

_WINDOW = 60
_MAX_ATTEMPTS = int(os.environ.get("AUTH_RATE_LIMIT", "5"))
_ENABLED = os.environ.get("AUTH_RATE_LIMIT_ENABLED", "1") == "1"
_REDIS_URL = os.environ.get("AUTH_REDIS_URL", "")

# S2: per-account lockout
_ACCOUNT_LOCKOUT_THRESHOLD = int(os.environ.get("AUTH_ACCOUNT_LOCKOUT_THRESHOLD", "10"))
_ACCOUNT_LOCKOUT_MINUTES = int(os.environ.get("AUTH_ACCOUNT_LOCKOUT_MINUTES", "30"))

_redis: Any = None


def _get_redis() -> Any:
    global _redis
    if _redis is None and _REDIS_URL:
        import redis

        _redis = redis.from_url(_REDIS_URL, decode_responses=True)  # type: ignore[no-untyped-call]
    return _redis


# ponytail: in-memory fallback for dev/test, Redis for prod multi-instance
_hits: dict[str, deque[float]] = defaultdict(deque)
_account_hits: dict[str, deque[float]] = defaultdict(deque)
_account_locked_until: dict[str, float] = {}


def reset() -> None:
    _hits.clear()
    _account_hits.clear()
    _account_locked_until.clear()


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


def is_account_locked(email: str) -> bool:
    """Check if an account is locked due to too many failed attempts."""
    if not _ENABLED:
        return False
    r = _get_redis()
    if r is not None:
        lock_key = f"rl:lock:{email}"
        return bool(r.exists(lock_key) == 1)
    else:
        until = _account_locked_until.get(email)
        if until is None:
            return False
        if time.monotonic() >= until:
            del _account_locked_until[email]
            _account_hits.pop(email, None)
            return False
        return True


def record_failed_login(email: str) -> None:
    """Record a failed login attempt; lock the account if threshold exceeded."""
    if not _ENABLED:
        return
    window = _ACCOUNT_LOCKOUT_MINUTES * 60
    r = _get_redis()
    if r is not None:
        key = f"rl:account:{email}"
        now = time.time()
        pipe = r.pipeline()
        pipe.zremrangebyscore(key, 0, now - window)
        pipe.zadd(key, {str(now): now})
        pipe.zcard(key)
        pipe.expire(key, window)
        _, _, count, _ = pipe.execute()
        if count >= _ACCOUNT_LOCKOUT_THRESHOLD:
            lock_key = f"rl:lock:{email}"
            r.setex(lock_key, _ACCOUNT_LOCKOUT_MINUTES * 60, "1")
    else:
        now = time.monotonic()
        q = _account_hits[email]
        while q and now - q[0] > window:
            q.popleft()
        q.append(now)
        if len(q) >= _ACCOUNT_LOCKOUT_THRESHOLD:
            _account_locked_until[email] = now + window


def clear_failed_logins(email: str) -> None:
    """Reset failed login counter on successful login."""
    r = _get_redis()
    if r is not None:
        r.delete(f"rl:account:{email}", f"rl:lock:{email}")
    else:
        _account_hits.pop(email, None)
        _account_locked_until.pop(email, None)
