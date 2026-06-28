"""Lighthouse gate for the portal workspace page (AGENTS_10 success criterion).

AGENTS_10: "Lighthouse: performance >=80, accessibility >=90 on the workspace
page." This test builds the SPA (if dist is stale), serves it on a loopback
port, and runs Lighthouse headless against it. It is gated by
``REQUIRES_PORTAL=1`` because it needs Chrome + lighthouse available and is
slower than the unit suite.

Skipped when:
    * ``REQUIRES_PORTAL`` is unset (default in CI).
    * Chrome / lighthouse are not installed.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DIST = REPO / "portal" / "dist"
INDEX = DIST / "index.html"


def _has(bin_name: str) -> bool:
    try:
        subprocess.run(["which", bin_name], check=True, capture_output=True, timeout=5)
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRES_PORTAL") or not _has("google-chrome"),
    reason="set REQUIRES_PORTAL=1 with google-chrome installed to run the Lighthouse gate",
)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_up(url: str, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:  # noqa: S310
                if resp.status == 200:
                    return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"{url} did not come up")


def _scores(url: str) -> dict[str, float]:
    out = "/tmp/fany-portal-lh.json"
    subprocess.run(
        [
            "npx",
            "-y",
            "lighthouse@latest",
            url,
            "--only-categories=performance,accessibility",
            "--output=json",
            f"--output-path={out}",
            "--chrome-flags=--headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage",
            "--quiet",
        ],
        check=True,
        cwd=str(REPO),
        timeout=240,
    )
    data = json.loads(Path(out).read_text())
    return {
        "performance": data["categories"]["performance"]["score"],
        "accessibility": data["categories"]["accessibility"]["score"],
    }


def test_portal_lighthouse_thresholds() -> None:  # pragma: no cover - gated
    # Ensure the SPA is built.
    if not INDEX.is_file():
        subprocess.run(["npm", "run", "build"], check=True, cwd=str(REPO / "portal"), timeout=120)
    assert INDEX.is_file(), "portal/dist/index.html missing after build"

    port = _free_port()
    server = subprocess.Popen(
        ["python3", "-m", "http.server", str(port), "--bind", "127.0.0.1"],
        cwd=str(DIST),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_up(f"http://127.0.0.1:{port}/")
        scores = _scores(f"http://127.0.0.1:{port}/")
    finally:
        server.terminate()
        server.wait(timeout=10)

    assert scores["performance"] >= 0.80, scores
    assert scores["accessibility"] >= 0.90, scores
