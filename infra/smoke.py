"""Minimal smoke service exposing /healthz and /readyz via fany_obs.

Readiness reflects real dependency health: the service reports ready only when
its backing stores (Postgres, FalkorDB, Redis) are reachable over TCP. Liveness
(/healthz) only proves the process is up, as usual.
"""
from __future__ import annotations

import os
import socket
from urllib.parse import urlparse

from fany_obs import build_health_app

_READY_DEPS: list[tuple[str, int]] = []


def _parse_host_port(url: str) -> tuple[str, int] | None:
    parsed = urlparse(url)
    host = parsed.hostname
    port = parsed.port
    if host and port:
        return host, port
    return None


def _init_deps() -> None:
    """Resolve dependency host/port from env once at import time."""
    deps: list[tuple[str, int]] = []
    for var in ("POSTGRES_DSN", "FALKORDB_URL", "REDIS_URL"):
        url = os.environ.get(var, "")
        hp = _parse_host_port(url)
        if hp is not None:
            deps.append(hp)
    _READY_DEPS[:] = deps


def _tcp_reachable(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _ready() -> bool:
    if not _READY_DEPS:
        # No dependency URLs configured: ready once the process is up.
        return True
    return all(_tcp_reachable(host, port) for host, port in _READY_DEPS)


_init_deps()
app = build_health_app("smoke", _ready)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8080)
