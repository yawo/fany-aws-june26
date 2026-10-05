"""Integration: live output service POST /output/pack (AGENTS_09).

Gated by ``REQUIRES_INFRA=1``. Mirrors the rules/audit infra-gated pattern.
Asserts the live output container serves ``POST /output/pack`` against its
real upstream services (agents / models / ingestion / audit) and renders the
one-page + analysis-pack PDFs, satisfying PLAN §6 ("services have an
integration test against real containers") for the output service.

The full Wirecard E2E gate already proves the container wiring is sound
(``tests/e2e/test_wirecard_synthetic.py::test_wirecard_pipeline_live_containers``); this
test is the per-service §6 bar: it hits the output service's own contract
endpoint rather than the stitched in-process pipeline.
"""

from __future__ import annotations

import io
import os
import time
from urllib.request import urlopen

import pytest
from pypdf import PdfReader

pytestmark = pytest.mark.integration

#: The output service port (compose maps OUTPUT_PORT -> container 8088).
_OUTPUT_PORT = os.environ.get("OUTPUT_PORT", "8088")


def _wait_for_output(timeout: float = 60.0) -> str:
    deadline = time.time() + timeout
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            with urlopen(f"http://localhost:{_OUTPUT_PORT}/healthz", timeout=2) as r:
                if 200 <= r.status < 300:
                    return f"http://localhost:{_OUTPUT_PORT}"
        except Exception as exc:
            last_err = exc
            time.sleep(1)
    raise AssertionError(f"output service never became healthy: {last_err}")


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_post_output_pack_live_serves_pdfs() -> None:
    import json
    import urllib.request

    base = _wait_for_output()
    # Use the Wirecard demo deal id so the upstream agents/models/audit
    # services have a seeded run to render.
    deal_id = os.environ.get("FANY_LIVE_DEAL_ID", "01J0DEALWIRE0000000000001")
    req = urllib.request.Request(
        f"{base}/output/pack?deal_id={deal_id}",
        data=b"",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    for key in ("one_page_pdf_url", "analysis_pack_pdf_url", "audit_json_url"):
        assert key in body, f"missing {key} in live pack response"
    one_url = body["one_page_pdf_url"]
    # Fetch the rendered one-page PDF back over the output service's download
    # endpoint to prove the live container round-trips the rendered artifact.
    with urllib.request.urlopen(f"{base}/{one_url.split('/', 3)[-1]}", timeout=30) as r:
        one_bytes = r.read()
    assert one_bytes[:4] == b"%PDF"
    assert len(PdfReader(io.BytesIO(one_bytes)).pages) == 1
