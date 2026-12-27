"""M7 production wiring: ingestion workbook payloads -> diligence run.

Proves the real run path (AgentsRunner + diligence) now produces a
reconciliation assessment from stored extraction payloads, instead of the
gate only accepting an injected assessment. Legacy runs (no loader, no
diligence, or no workbooks) stay not_assessed.
"""

from __future__ import annotations

import io
from typing import Any

from fany_agents.diligence.reconciliation_feed import build_reconciliation
from fany_agents.harness import AgentsRunner, CapturingAuditBus
from fany_agents.harness.checkpointer import build_sqlite_checkpointer
from fany_agents.router import InMemorySpecialistRegistry
from fany_config.reconciliation import Reliability
from fany_ingestion.extractor import extract
from openpyxl import Workbook

from tests.agents.conftest import StubSpecialist, pl_graph

DEAL = "01J0DEAL000000000000000001"
DOC = "01J0DOC0000000000000000001"
DILIGENCE = {
    "workflow": "financial_dd",
    "workstreams": ["data_room", "financial_dd"],
    "context": {"currency": "EUR", "periods": ["FY2024"], "deal_multiple": 8.0},
}
BALANCED = [
    ["512000", "Banque", 1000, None, "detail"],
    ["411000", "Clients", 500, None, "detail"],
    ["101000", "Capital", None, 900, "detail"],
    ["401000", "Fournisseurs", None, 600, "detail"],
]


def _tb_bytes(rows: list[list[Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "TB"
    ws.append(["currency=EUR", "scale=1", "period=2024-12"])
    ws.append(["account_code", "account_label", "debit", "credit", "row_type"])
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _feed(rows: list[list[Any]] = BALANCED) -> list[dict[str, Any]]:
    """What the production loader returns: ingestion extraction payload."""
    payload = extract(_tb_bytes(rows), "tb.xlsx").to_dict()
    return [{"document_id": DOC, "filename": "tb.xlsx", "extraction": payload}]


# --------------------------------------------------------------- feed unit


def test_feed_balanced_workbook_high_reliability_with_document_refs() -> None:
    assessment = build_reconciliation(_feed(), expected_periods=["FY2024"])
    assert assessment is not None
    assert assessment.reliability is Reliability.HIGH
    assert assessment.record_count == 4
    assert all(r.document_id == DOC for r in assessment.records)
    assert assessment.missing_periods == []  # FY label does not gate monthly


def test_feed_no_workbooks_is_not_assessed() -> None:
    assert build_reconciliation([]) is None
    pdf = [{"document_id": DOC, "filename": "report.pdf", "extraction": {"pages": 3}}]
    assert build_reconciliation(pdf) is None


def test_feed_pending_workbook_gates_low() -> None:
    pending = [{"document_id": DOC, "filename": "tb.xlsx", "extraction": None}]
    assessment = build_reconciliation(pending)
    assert assessment is not None
    assert assessment.reliability is Reliability.LOW
    assert assessment.conditional is True
    assert assessment.exceptions[0].kind == "extraction_pending"


def test_feed_malformed_payload_gates_low() -> None:
    bad = [
        {
            "document_id": DOC,
            "filename": "tb.xlsx",
            "extraction": {"reconciliation": {"records": [{"id": "x"}]}},
        }
    ]
    assessment = build_reconciliation(bad)
    assert assessment is not None
    assert assessment.reliability is Reliability.LOW
    assert assessment.exceptions[0].kind == "unreadable_workbook"


def test_feed_duplicate_workbook_excluded_once() -> None:
    feed = _feed() + [
        {
            "document_id": "01J0DOC0000000000000000002",
            "filename": "tb-copy.xlsx",
            "extraction": _feed()[0]["extraction"],
        }
    ]
    assessment = build_reconciliation(feed)
    assert assessment is not None
    assert assessment.record_count == 4  # second copy excluded
    assert any(e.kind == "duplicate_workbook" for e in assessment.exceptions)
    assert assessment.reliability is Reliability.LOW


def test_feed_missing_month_period_gates() -> None:
    assessment = build_reconciliation(_feed(), expected_periods=["2024-11"])
    assert assessment is not None
    assert assessment.missing_periods == ["2024-11"]
    assert assessment.reliability is Reliability.LOW


# ------------------------------------------------------------ run path e2e


def _runner(loader: Any | None) -> AgentsRunner:
    registry = InMemorySpecialistRegistry()
    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    return AgentsRunner(
        registry=registry,
        audit_bus=CapturingAuditBus(),
        checkpointer=build_sqlite_checkpointer(),
        reconciliation_loader=loader,
    )


def _run(loader: Any | None, diligence: Any | None = DILIGENCE) -> Any:
    return _runner(loader).start_run(
        DEAL,
        graph_slice=pl_graph(),
        rule_adjustments=[],
        rule_flags=[],
        diligence=diligence,
    )


def test_real_run_produces_reconciliation_assessment() -> None:
    state = _run(lambda deal_id: _feed())
    assert state.status == "completed"
    result = state.diligence_result
    assert result is not None
    assessment = result["reconciliation_assessment"]
    assert assessment is not None
    assert assessment["reliability"] == "high"
    assert assessment["record_count"] == 4
    assert result["ingestion_assessment"]["reconciliation_reliability"] == "high"


def test_real_run_failed_tieout_proposes_finding_and_caps() -> None:
    rows = [row[:] for row in BALANCED]
    rows[0][2] = 1250  # debit exceeds credit by 250
    state = _run(lambda deal_id: _feed(rows))
    result = state.diligence_result
    assert result is not None
    assert result["reconciliation_assessment"]["reliability"] == "low"
    assert result["reconciliation_assessment"]["conditional"] is True
    assert result["conclusion_status"] == "partial"  # capped, never supported
    recon = [f for f in result["findings"] if f["category"] == "reconciliation"]
    assert len(recon) == 1
    assert recon[0]["status"] == "proposed"
    assert recon[0]["amount"] == 250.0
    assert recon[0]["source_refs"][0]["document_id"] == DOC
    assert recon[0]["source_refs"][0]["sheet"] == "TB"


def test_real_run_loader_failure_gates_low_not_silent() -> None:
    def _boom(deal_id: str) -> list[dict[str, Any]]:
        raise RuntimeError("ingestion unreachable")

    state = _run(_boom)
    assert state.status == "completed"  # legacy run semantics unchanged
    result = state.diligence_result
    assert result is not None
    assert result["reconciliation_assessment"]["reliability"] == "low"
    assert "ingestion unreachable" in str(result["reconciliation_assessment"])


def test_real_run_without_loader_unchanged_not_assessed() -> None:
    state = _run(None)
    result = state.diligence_result
    assert result is not None
    assert result["reconciliation_assessment"] is None
    assert "reconciliation_reliability" not in result["ingestion_assessment"]


def test_legacy_run_without_diligence_never_calls_loader() -> None:
    calls: list[str] = []

    def _loader(deal_id: str) -> list[dict[str, Any]]:
        calls.append(deal_id)
        return _feed()

    state = _run(_loader, diligence=None)
    assert state.status == "completed"
    assert state.diligence_result is None
    assert calls == []


def test_feed_stamps_inventory_entity_name_f4() -> None:
    feed = _feed()
    feed[0]["entity_name"] = "HoldCo SAS"
    assessment = build_reconciliation(feed)
    assert assessment is not None
    assert {r.entity for r in assessment.records} == {"HoldCo SAS"}
