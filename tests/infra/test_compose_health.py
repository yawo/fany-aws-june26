"""Integration: after `up`, hit each service's /healthz endpoint.

Gated by REQUIRES_INFRA=1 so unit test runs stay hermetic.
"""

from __future__ import annotations

import os
import socket
import time
from urllib.request import urlopen

import pytest

pytestmark = pytest.mark.integration


def _wait_for_http(url: str, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=2) as r:  # noqa: S310
                if 200 <= r.status < 300:
                    return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(1)
    raise AssertionError(f"{url} never became healthy: {last_err}")


def _port_open(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_smoke_healthz_and_readyz() -> None:
    _wait_for_http("http://localhost:8080/healthz")
    _wait_for_http("http://localhost:8080/readyz")


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_postgres_port_open() -> None:
    assert _port_open("localhost", 5432)


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_falkordb_port_open() -> None:
    assert _port_open("localhost", 7379)


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_minio_port_open() -> None:
    assert _port_open("localhost", 9000)
