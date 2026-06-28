"""Integration: arq-scheduler container healthy + cron config parses + queue accepts jobs.

Gated by REQUIRES_INFRA=1.
"""

from __future__ import annotations

import os
import subprocess
import time

import pytest

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_arq_scheduler_container_healthy() -> None:
    """The arq-scheduler container reaches healthy status."""
    deadline = time.time() + 90
    while time.time() < deadline:
        ps = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                "infra/docker-compose.yml",
                "ps",
                "--format",
                "json",
                "arq-scheduler",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if "healthy" in ps.stdout:
            return
        time.sleep(3)
    raise AssertionError(f"arq-scheduler never became healthy:\n{ps.stdout}\n{ps.stderr}")


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_arq_cron_config_parses() -> None:
    """The in-container cron config parses without error."""
    result = subprocess.run(
        [
            "docker",
            "exec",
            "fany-arq-scheduler",
            "python",
            "-c",
            "from arq_worker import _cron_jobs; print(len(_cron_jobs()))",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"cron parse failed: {result.stderr}"
    assert int(result.stdout.strip()) >= 1


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_arq_queue_accepts_job() -> None:
    """Enqueue the ping task and confirm the worker returns pong."""
    result = subprocess.run(
        [
            "docker",
            "exec",
            "fany-arq-scheduler",
            "python",
            "-c",
            "import asyncio; from arq import create_pool; from arq_worker import RedisSettings, parse_redis_settings, REDIS_URL\n"
            "async def main():\n"
            "    pool = await create_pool(parse_redis_settings(REDIS_URL))\n"
            "    job = await pool.enqueue_job('ping')\n"
            "    res = await job.result(timeout=10)\n"
            "    print(res)\n"
            "asyncio.run(main())",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"enqueue failed: {result.stderr}\n{result.stdout}"
    assert "pong" in result.stdout
