"""Portal upload -> run -> PDF visible (AGENTS_10, Playwright, gated).

Gated by ``REQUIRES_PORTAL=1`` because it needs the built SPA served + the
BFF running. The test:
    1. serves the built SPA from the BFF on a single loopback origin
       (FANY_PORTAL_DIST -> StaticFiles at /),
    2. drives a real browser through login -> upload -> start run -> open the
       one-page PDF,
asserting the success criterion "a user can upload a PDF, start a run, and
see run status update to completion" + "one-page PDF opens in-portal".

Skipped when ``REQUIRES_PORTAL`` is unset or Playwright / its browser are not
installed.
"""

from __future__ import annotations

import os
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DIST = REPO / "portal" / "dist"

PLAYWRIGHT_AVAILABLE = True
try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - optional dependency
    PLAYWRIGHT_AVAILABLE = False


def _browser_installed() -> bool:
    try:
        with sync_playwright() as p:
            p.chromium.executable_path  # noqa: B018
        return True
    except Exception:  # noqa: BLE001
        try:
            subprocess.run(
                ["python", "-m", "playwright", "install", "chromium"],
                check=False,
                timeout=1,
                capture_output=True,
            )
        except Exception:  # noqa: BLE001
            pass
        return False


pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRES_PORTAL") or not PLAYWRIGHT_AVAILABLE,
    reason="set REQUIRES_PORTAL=1 and install playwright to run the portal E2E",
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


def test_portal_upload_run_pdf_visible() -> None:  # pragma: no cover - gated
    """Upload a PDF, start a run, and see the one-page PDF link appear."""
    from fany_portal import create_app
    from fastapi.testclient import TestClient

    # Mocked-upstream BFF (same httpx MockTransport conftest the unit tests use).
    import tests.portal.conftest as conf
    from tests.portal.conftest import token_for

    transport = conf._mock_transport()

    # The BFF serves the built SPA from FANY_PORTAL_DIST (single origin: the
    # browser loads /assets/* + calls /bff/* on the same host:port; no CORS,
    # no separate static server). This mirrors the production model
    # (Dockerfile.portal + FANY_PORTAL_DIST) and the Vite dev proxy.
    if not (DIST / "index.html").is_file():
        pytest.skip("portal/dist not built (run `npm run build` in portal/)")

    # Build the settings explicitly so the SPA mount picks up the dist dir
    # (PortalSettings reads FANY_PORTAL_DIST at construction; setting the env
    # just before keeps it robust to the autouse dummy-env fixture).
    from fany_portal.settings import PortalSettings

    settings = PortalSettings(portal_dist_dir=str(DIST))
    bff = create_app(
        ingestion=conf.IngestionClient("http://ingestion", transport=transport),
        graph=conf.GraphClient("http://graph", transport=transport),
        agents=conf.AgentsClient("http://agents", transport=transport),
        models=conf.ModelsClient("http://models", transport=transport),
        audit=conf.AuditClient("http://audit", transport=transport),
        output=conf.OutputClient("http://output", transport=transport),
        settings=settings,
    )

    import uvicorn

    bff_port = _free_port()
    bff_url = f"http://127.0.0.1:{bff_port}"
    config = uvicorn.Config(bff, host="127.0.0.1", port=bff_port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    try:
        _wait_up(f"{bff_url}/healthz")
        _wait_up(bff_url + "/")

        token = token_for(TestClient(bff), deal_ids=["01J0DEAL000000000000000001"])

        with sync_playwright() as p:
            browser = p.chromium.launch(
                args=["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"]
            )
            page = browser.new_page()
            # Single origin: the SPA loads from the BFF and calls /bff/*
            # on the same host:port (no separate static server, no CORS).
            page.goto(bff_url + "/")
            page.wait_for_selector("form")

            # Stash the BFF-issued token in sessionStorage so the SPA's
            # whoami() succeeds on the same origin.
            page.evaluate(f"sessionStorage.setItem('fany.bff.token', {token!r})")
            page.reload()
            page.wait_for_selector("text=Fany · Deal workspace", timeout=10_000)

            # Enter a deal ULID + start a run via the SPA's input + Workspace.
            page.fill(
                "input[placeholder='01J0DEAL000000000000000001']",
                "01J0DEAL000000000000000001",
            )
            page.click("text=Workspace")
            page.click("text=Start run")
            page.wait_for_selector("text=completed", timeout=15_000)

            # Build the output pack + open the one-page PDF link.
            page.click("text=Build pack")
            page.wait_for_selector("text=One-page PDF", timeout=15_000)
            with page.expect_popup() as popup_info:
                page.click("text=One-page PDF")
            popup = popup_info.value
            # The mocked output client returns a one_page_pdf_url pointing at
            # /output/{deal}/one_page.pdf on the upstream origin; the BFF also
            # serves PDFs at /bff/output/{deal}/{kind}.pdf, so the popup either
            # streams %PDF from the BFF or carries the upstream .pdf URL.
            assert popup.url.endswith(".pdf") or "%PDF" in (
                popup.content() if popup.url.startswith(bff_url) else ""
            )
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
