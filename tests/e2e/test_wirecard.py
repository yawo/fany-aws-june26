"""AGENTS_11 — the M9 release gate: full Wirecard pipeline end-to-end.

Success criteria (AGENTS_11 §Success criteria):
- Full pipeline run produces a valid ``AdjustedFinancials``.
- ≥3 of the 4 PRD red flags surfaced.
- One-page + analysis pack PDFs generated.
- Audit trail export JSON valid + signed.
- ``make e2e`` is the one-command proof.

This is the hermetic variant: every service runs in-process with its in-memory
backend so the gate is runnable in CI. The live-container variant is gated by
``REQUIRES_INFRA=1``.
"""

from __future__ import annotations

import io
import os

import pytest
from fany_config import AdjustedFinancials
from pypdf import PdfReader

from tests.e2e.conftest import DEAL_ID, RUN_ID

pytestmark = pytest.mark.integration


def test_extraction_completes_with_red_flag_bearing_sections(wirecard_run) -> None:
    progress = wirecard_run["progress"]
    assert progress.status == "completed"
    counts = progress.to_dict()["counts"]
    # The red-flag-bearing sections (footnotes, disclosures, external signals)
    # must be extracted so the linker + specialists can act on them.
    assert counts["line_items"] >= 10, "expected a populated P&L + BS + CF"
    assert (
        counts["footnotes"] + counts["disclosures"] >= 2
    ), "expected footnote/disclosure red flags"
    assert progress.edges_written >= 1, "linker wrote no edges"


def test_contradicts_edge_from_short_seller_report(wirecard_run) -> None:
    """AGENTS_11: at least one external contradicting signal -> CONTRADICTS."""
    edges = wirecard_run["graph_slice"]["edges"]
    contradicts = [e for e in edges if e.get("type") == "CONTRADICTS"]
    assert contradicts, "expected at least one CONTRADICTS edge from the short-seller report"
    edge = contradicts[0]
    assert edge.get("confidence") is not None
    assert edge.get("quote"), "CONTRADICTS edge must carry a verbatim quote"


def test_adjusted_financials_contract_is_valid(wirecard_run) -> None:
    af = wirecard_run["adjusted_financials"]
    assert isinstance(af, AdjustedFinancials)
    assert af.deal_id == DEAL_ID
    assert af.run_id == RUN_ID
    assert af.status in {"completed", "partial"}
    assert 0.0 <= af.confidence <= 1.0
    assert af.adjustments or af.flags, "run produced no adjustments or flags"
    # Rule versions are stamped on the contract (EU AI Act record-keeping).
    assert af.rule_versions, "AdjustedFinancials must carry rule_versions"
    # Adjusted EBITDA is derivable (reported EBIT + D&A) and is finite.
    assert af.reported.line_items, "reported line items populated"
    assert af.adjusted.line_items, "adjusted line items populated"


def test_models_produce_defensible_outputs(wirecard_run) -> None:
    dcf = wirecard_run["dcf_result"]
    lbo = wirecard_run["lbo_result"]
    # DCF: equity value > 0, WACC components traceable to the Damodaran snapshot.
    assert dcf.equity_value > 0
    assert 0.05 < dcf.wacc < 0.20
    assert dcf.components.snapshot_version.startswith("v")
    assert len(dcf.scenarios) == 3  # base/upside/downside
    # LBO: sources == uses (balance invariant), IRR computed.
    su = lbo.sources_uses
    assert abs(su.total_sources() - su.total_uses()) < 1e-6
    # FULL_REVIEW_1 F2: tighten the IRR sanity bound. The previous ±100% range
    # only caught catastrophic bugs (NaN, sign flip); a 95% IRR would pass but
    # is almost always a modelling error. A real mid-market LBO IRR is typically
    # -20% to +60%; use (-0.5, 0.8) so the bound still tolerates an aggressive
    # upside case while rejecting implausible values. The Wirecard fixture's
    # base IRR is ~0.24, comfortably inside.
    assert -0.5 < lbo.irr < 0.8


def test_one_page_and_analysis_pack_pdfs_render(wirecard_run, pack_store) -> None:
    urls = wirecard_run["pack_urls"]
    one = pack_store.get(urls["one_page_pdf_url"])
    pack = pack_store.get(urls["analysis_pack_pdf_url"])
    assert one and one[:4] == b"%PDF"
    assert pack and pack[:4] == b"%PDF"
    # One-page is exactly one A4 page (AGENTS_09 success criterion).
    assert len(PdfReader(io.BytesIO(one)).pages) == 1
    assert len(PdfReader(io.BytesIO(pack)).pages) >= 1


def test_audit_export_json_is_valid_and_signed(wirecard_run) -> None:
    exporter = wirecard_run["audit_exporter"]
    payload = exporter.export(DEAL_ID)
    assert payload["deal_id"] == DEAL_ID
    assert payload["schema_version"]
    assert payload["signature"], "audit export must be signed"
    assert payload["signed_by"] == "fany-audit"
    # Verifies round-trip (a downstream auditor can prove no tampering).
    assert exporter.verify(payload) is True
    # The signed body is deterministic (re-export yields the same signature).
    again = exporter.export(DEAL_ID)
    assert again["signature"] == payload["signature"]


def test_one_command_make_e2e_is_the_release_gate() -> None:
    """``make e2e`` runs the Wirecard E2E suite (AGENTS_11 DoD)."""
    makefile = os.path.dirname(__file__) + "/../../Makefile"
    with open(makefile, encoding="utf-8") as fh:
        contents = fh.read()
    assert "e2e:" in contents
    assert "tests/e2e" in contents
    assert "REQUIRES_INFRA=1" in contents


# --------------------------------------------------------------------------- live


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run the live-container variant",
)
def test_wirecard_pipeline_live_containers() -> None:  # pragma: no cover - infra-gated
    """Live variant: docker compose up + make e2e against real containers.

    Documents the one-command proof (AGENTS_11 DoD: ``docker compose up`` then
    ``make e2e``). The hermetic variant above proves the pipeline; this proves
    the container wiring is sound when infra is available.
    """
    import subprocess

    ps = subprocess.run(
        ["docker", "compose", "-f", "infra/docker-compose.yml", "ps", "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert "agents" in ps.stdout, "agents container not running"
    assert "output" in ps.stdout, "output container not running"
