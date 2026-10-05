"""Shared fixtures for AGENTS_09 output-layer tests.

Hermetic: every upstream (adjusted financials, model results, coverage map,
audit export) is an in-memory stub. The PDF renderer + pack assembler run for
real so the success criteria (one-page exactly one page, bridge math, ranked
red flags, citations resolve) are genuinely exercised.
"""

from __future__ import annotations

from typing import Any

import pytest
from fany_config import AdjustedFinancials, AdjustmentLine, FlagLine, ReportedFinancials
from fany_output.contracts import (
    OutputContext,
    SourceRef,
)
from fany_output.pack_service import (
    NullPackStore,
    OutputPackService,
)
from fany_output.render import PackRenderer

DEAL = "01J0DEAL000000000000000001"
RUN = "01J0RUN0000000000000000001"
RULES_VERSION = "1.0.0"


def _line(ulid: str, canonical: str, value: float) -> dict[str, Any]:
    return {"ulid": ulid, "canonical_ifrs": canonical, "value": value, "reported_label": canonical}


def _build_adjusted_financials() -> AdjustedFinancials:
    reported_items = [
        _line("01J0PRN0000000000000000RVZ", "Revenue", 10_000_000.0),
        _line("01J0PEB0000000000000000EBZ", "OperatingProfitEBIT", 2_500_000.0),
        _line("01J0PDA0000000000000000DAZ", "DepreciationAndAmortisation", 500_000.0),
        _line("01J0PCX0000000000000000CXZ", "CapitalExpenditure", 600_000.0),
        _line("01J0PEX0000000000000000PEZ", "OtherOperatingExpense", 250_000.0),
    ]
    # Adjusted EBITDA: reported EBIT (2.5M) + one-off add-back (250k) = 2.75M.
    adjusted_items = [
        _line("01J0PRN0000000000000000RVZ", "Revenue", 10_000_000.0),
        _line("01J0PEB0000000000000000EBZ", "OperatingProfitEBIT", 2_750_000.0),
        _line("01J0PDA0000000000000000DAZ", "DepreciationAndAmortisation", 500_000.0),
        _line("01J0PCX0000000000000000CXZ", "CapitalExpenditure", 600_000.0),
        _line("01J0PEX0000000000000000PEZ", "OtherOperatingExpense", 0.0),
    ]
    return AdjustedFinancials(
        deal_id=DEAL,
        run_id=RUN,
        reported=ReportedFinancials(
            deal_id=DEAL,
            ebitda=2_500_000.0,
            revenue=10_000_000.0,
            line_items=reported_items,
        ),
        adjusted=ReportedFinancials(
            deal_id=DEAL,
            ebitda=2_750_000.0,
            revenue=10_000_000.0,
            line_items=adjusted_items,
        ),
        adjustments=[
            AdjustmentLine(
                ulid="01J0ADP00000000000000001AB",
                deal_id=DEAL,
                line_item_ulid="01J0PEX0000000000000000PEZ",
                delta_amount=250_000.0,
                rationale="One-off restructuring charge added back; non-recurring per note 14.",
                confidence=0.85,
                ifrs_ref="IAS 1.99",
                rule_id="cfi.expense.add_back.one_off",
                rule_version=RULES_VERSION,
                agent_name="expense",
                source_refs=["01J0PEX0000000000000000PEZ"],
                impact_estimate=250_000.0,
            )
        ],
        flags=[
            FlagLine(
                ulid="01J0FGP00000000000000001AB",
                deal_id=DEAL,
                target_ulid="01J0PRN0000000000000000RVZ",
                category="Revenue recognition — related party concentration",
                materiality="high",
                confidence=0.78,
                recommended_verification="Confirm related-party revenue with the customer list and contracts.",
                ifrs_ref="IFRS 15",
                rule_id="cfi.revenue.related_party",
                rule_version=RULES_VERSION,
                agent_name="revenue",
                source_refs=["01J0PRN0000000000000000RVZ"],
            ),
            FlagLine(
                ulid="01J0FGP00000000000000002AB",
                deal_id=DEAL,
                target_ulid="01J0PCX0000000000000000CXZ",
                category="Working capital — capex understated",
                materiality="medium",
                confidence=0.65,
                recommended_verification="Cross-check capex against the cash-flow statement and fixed-asset register.",
                ifrs_ref="IAS 16",
                rule_id="cfi.working_capital.capex",
                rule_version=RULES_VERSION,
                agent_name="working_capital",
                source_refs=["01J0PCX0000000000000000CXZ"],
            ),
        ],
        confidence=0.82,
        rule_versions=[RULES_VERSION],
    )


@pytest.fixture
def adjusted_financials() -> AdjustedFinancials:
    return _build_adjusted_financials()


class StubAFLoader:
    def __init__(self, af: AdjustedFinancials) -> None:
        self._af = af

    def load(self, deal_id: str) -> AdjustedFinancials:
        return self._af


class StubModelLoader:
    def __init__(self) -> None:
        self.dcf = {
            "run_id": "01J0DCP00000000000000001AB",
            "deal_id": DEAL,
            "equity_value": 18_500_000.0,
            "enterprise_value": 22_000_000.0,
            "wacc": 0.089,
            "snapshot_version": "v20260101",
            "scenarios": [
                {
                    "scenario": "base",
                    "enterprise_value": 22_000_000.0,
                    "equity_value": 18_500_000.0,
                    "narrative": "Base case holds growth at 3%; growth is the single driving assumption.",
                },
                {
                    "scenario": "upside",
                    "enterprise_value": 25_000_000.0,
                    "equity_value": 21_500_000.0,
                    "narrative": "Upside raises growth by +2pp to 5%.",
                },
                {
                    "scenario": "downside",
                    "enterprise_value": 19_000_000.0,
                    "equity_value": 15_500_000.0,
                    "narrative": "Downside cuts growth by 2pp to 1%.",
                },
            ],
        }
        self.lbo = {
            "run_id": "01J0BGP00000000000000001AB",
            "deal_id": DEAL,
            "irr": 0.22,
            "moic": 2.1,
            "scenarios": [
                {
                    "scenario": "base",
                    "irr": 0.22,
                    "moic": 2.1,
                    "exit_ev": 24_000_000.0,
                    "narrative": "Base exit multiple equals entry at 8.0x.",
                },
                {
                    "scenario": "upside",
                    "irr": 0.31,
                    "moic": 2.8,
                    "exit_ev": 27_000_000.0,
                    "narrative": "Upside exit multiple +1.0x to 9.0x.",
                },
                {
                    "scenario": "downside",
                    "irr": 0.12,
                    "moic": 1.4,
                    "exit_ev": 21_000_000.0,
                    "narrative": "Downside exit multiple -1.0x to 7.0x.",
                },
            ],
        }

    def load_dcf(self, deal_id: str) -> dict[str, Any] | None:
        return dict(self.dcf)

    def load_lbo(self, deal_id: str) -> dict[str, Any] | None:
        return dict(self.lbo)


class StubCoverageLoader:
    def load(self, deal_id: str) -> dict[str, Any]:
        return {
            "deal_id": deal_id,
            "analysed": [
                {
                    "ulid": "01J0DOC000000000000000001",
                    "kind": "annual_report",
                    "filename": "ar_2024.pdf",
                    "status": "extracted",
                },
                {
                    "ulid": "01J0DOC000000000000000002",
                    "kind": "interim",
                    "filename": "h1_2024.pdf",
                    "status": "received",
                },
            ],
            "missing": [{"kind": "audit_opinion"}],
            "requested": [{"kind": "covenant_compliance"}],
            "not_applicable": [{"kind": "management_letter"}],
            "counts": {
                "analysed": 2,
                "missing": 1,
                "requested": 1,
                "not_applicable": 1,
                "checklist_types": 4,
            },
        }


class StubAuditLoader:
    def load(self, deal_id: str) -> dict[str, Any]:
        return {
            "deal_id": deal_id,
            "schema_version": "1.0.0",
            "exported_at": "2026-06-27T00:00:00+00:00",
            "signature": "deadbeef" * 8,
            "count": 7,
            "events": [],
        }


class StubEvidenceLoader:
    def __init__(self, adjusted_financials: AdjustedFinancials) -> None:
        adjustment = adjusted_financials.adjustments[0]
        first_flag = adjusted_financials.flags[0]
        second_flag = adjusted_financials.flags[1]
        self._refs = {
            adjustment.ulid: [SourceRef(document_id=adjustment.source_refs[0], page=47)],
            first_flag.ulid: [SourceRef(document_id=first_flag.source_refs[0], page=12)],
            second_flag.ulid: [SourceRef(document_id=second_flag.source_refs[0], page=31)],
        }

    def load(self, entity_id: str) -> list[SourceRef]:
        return list(self._refs.get(entity_id, []))


@pytest.fixture
def af_loader(adjusted_financials: AdjustedFinancials) -> StubAFLoader:
    return StubAFLoader(adjusted_financials)


@pytest.fixture
def models_loader() -> StubModelLoader:
    return StubModelLoader()


@pytest.fixture
def coverage_loader() -> StubCoverageLoader:
    return StubCoverageLoader()


@pytest.fixture
def audit_loader() -> StubAuditLoader:
    return StubAuditLoader()


@pytest.fixture
def pack_service(
    af_loader: StubAFLoader,
    adjusted_financials: AdjustedFinancials,
    models_loader: StubModelLoader,
    coverage_loader: StubCoverageLoader,
    audit_loader: StubAuditLoader,
) -> OutputPackService:
    return OutputPackService(
        af_loader=af_loader,
        models_loader=models_loader,
        coverage_loader=coverage_loader,
        audit_loader=audit_loader,
        evidence_loader=StubEvidenceLoader(adjusted_financials),
    )


@pytest.fixture
def output_context(pack_service: OutputPackService) -> OutputContext:
    return pack_service.build_context(DEAL)


@pytest.fixture
def rendered(output_context: OutputContext):
    return PackRenderer().render(output_context)


@pytest.fixture
def pack_store() -> NullPackStore:
    return NullPackStore(base_url="http://output:8088")
