"""Integration: live Damodaran refresh against the arq-scheduler container (AGENTS_07).

Gated by ``REQUIRES_INFRA=1``. Mirrors the rules/audit infra-gated pattern.
Asserts the live models service (or the refresh job wired through the
arq-scheduler container) produces a versioned Damodaran snapshot, satisfying
PLAN §6 ("services have an integration test against real containers") for the
models service.

The arq cron job hits the public network (Stern NYU pages); in CI without
egress the refresh falls back to fixtures (``used_fixtures=True``) and still
writes a versioned snapshot, which is the contract this test asserts. The
``POST /models/damodaran/refresh`` endpoint is the same path the scheduler
calls, so this exercises the live container wiring end-to-end.
"""

from __future__ import annotations

import os
import time
from urllib.request import urlopen

import pytest

pytestmark = pytest.mark.integration

#: The models service port (compose maps MODELS_PORT -> container 8086).
_MODELS_PORT = os.environ.get("MODELS_PORT", "8086")


def _wait_for_models(timeout: float = 60.0) -> str:
    deadline = time.time() + timeout
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            with urlopen(f"http://localhost:{_MODELS_PORT}/healthz", timeout=2) as r:
                if 200 <= r.status < 300:
                    return f"http://localhost:{_MODELS_PORT}"
        except Exception as exc:
            last_err = exc
            time.sleep(1)
    raise AssertionError(f"models service never became healthy: {last_err}")


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_damodaran_refresh_endpoint_writes_versioned_snapshot() -> None:
    """``POST /models/damodaran/refresh`` writes a versioned snapshot."""
    import json
    import urllib.request

    base = _wait_for_models()
    req = urllib.request.Request(
        f"{base}/models/damodaran/refresh",
        data=b"",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    assert body["version"].startswith("v"), f"unexpected version: {body.get('version')}"
    # Fixture fallback is acceptable in CI without egress; the contract is
    # that a versioned snapshot is written either way.
    assert "changed" in body
    assert "used_fixtures" in body
    assert isinstance(body.get("files"), dict)
