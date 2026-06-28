"""Load test placeholder (AGENTS_01 integration).

Gated by REQUIRES_LOAD_TEST=1. Run via `make load-test`.
"""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.load


@pytest.mark.skipif(
    os.environ.get("REQUIRES_LOAD_TEST") != "1",
    reason="set REQUIRES_LOAD_TEST=1 to run load tests",
)
def test_ingestion_50_page_pdf_within_60s() -> None:
    # AGENTS_01 will fill this in once the ingestion service exists.
    pytest.skip("AGENTS_01 ingestion pipeline not implemented yet")
