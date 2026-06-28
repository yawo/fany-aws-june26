"""Golden snapshot regression (AGENTS_11 — M9 success criterion).

"Golden snapshot regression: re-run produces structurally equivalent output
(allow LLM-nondeterminism tolerance, documented)."

The snapshot is structural, not byte-identical: ULIDs minted by ``new_id()``
(audit-event / adjustment / flag rows) and ISO-8601 timestamps are normalised
away before comparison so the same pipeline + deterministic ``judgment`` stand-in
produces the same snapshot on every run (see ``_golden.normalise_*``).

Two committed artifacts:
- ``golden/one_page.txt``   — normalised text of the one-page PDF.
- ``golden/adjusted_financials.json`` — normalised AdjustedFinancials payload
  (reported line items, adjustments, flags, confidence, rule versions).

Re-generate with ``FANY_REGEN_GOLDEN=1 uv run pytest tests/e2e/test_golden_snapshot.py``
when the contract intentionally changes; commit the new artifacts so CI guards
the new baseline.
"""

from __future__ import annotations

import json
import os

import pytest

from tests.e2e._golden import (
    golden_exists,
    normalise_json,
    normalise_text,
    one_page_text,
    read_golden,
    write_golden,
)
from tests.e2e.conftest import DEAL_ID, RUN_ID

pytestmark = pytest.mark.integration


def _maybe_regen(name: str, content: str) -> None:
    if os.environ.get("FANY_REGEN_GOLDEN") == "1":
        write_golden(name, content)


def test_one_page_pdf_text_matches_golden(wirecard_run) -> None:
    one_page = wirecard_run["rendered"].one_page_pdf
    actual = normalise_text(one_page_text(one_page))
    _maybe_regen("one_page.txt", actual)
    assert golden_exists("one_page.txt"), (
        "golden/one_page.txt missing; regenerate with "
        "FANY_REGEN_GOLDEN=1 uv run pytest tests/e2e/test_golden_snapshot.py"
    )
    expected = normalise_text(read_golden("one_page.txt"))
    assert actual == expected, (
        "one-page PDF text drifted from golden snapshot; re-run with "
        "FANY_REGEN_GOLDEN=1 to regenerate if the change is intentional."
    )


def test_adjusted_financials_payload_matches_golden(wirecard_run) -> None:
    af = wirecard_run["adjusted_financials"]
    payload = normalise_json(af.model_dump(mode="json"))
    actual = json.dumps(payload, sort_keys=True, indent=2)
    _maybe_regen("adjusted_financials.json", actual)
    assert golden_exists("adjusted_financials.json"), (
        "golden/adjusted_financials.json missing; regenerate with "
        "FANY_REGEN_GOLDEN=1 uv run pytest tests/e2e/test_golden_snapshot.py"
    )
    expected = json.dumps(
        normalise_json(json.loads(read_golden("adjusted_financials.json"))),
        sort_keys=True,
        indent=2,
    )
    assert actual == expected, (
        "AdjustedFinancials payload drifted from golden snapshot; re-run with "
        "FANY_REGEN_GOLDEN=1 to regenerate if the change is intentional."
    )


def test_golden_snapshot_carries_deal_and_run_id(wirecard_run) -> None:
    """The golden payload must be the Wirecard deal (regression anchor)."""
    af = wirecard_run["adjusted_financials"]
    assert af.deal_id == DEAL_ID
    assert af.run_id == RUN_ID
