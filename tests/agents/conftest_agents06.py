"""Shared fixtures for AGENTS_06 specialist tests.

Hermetic: no live LLM (``judgment_fn=None``), in-memory registry, the
default sqlite checkpointer from the AGENTS_05 conftest. Fixture graphs model
Wirecard-style anomalies so each specialist has an evidence-backed path to a
flag or adjustment.
"""

from __future__ import annotations

from typing import Any

import pytest
from fany_agents.harness import AgentsRunner, CapturingAuditBus
from fany_agents.harness.checkpointer import build_sqlite_checkpointer as _sqlite
from fany_agents.router import InMemorySpecialistRegistry
from fany_agents.specialists import (
    BalanceSheetQualitySpecialist,
    ExpenseNormalisationSpecialist,
    ManagementIntegritySpecialist,
    RevenueRecognitionSpecialist,
    WorkingCapitalSpecialist,
    default_registry,
)

DOC_ULID = "01J0DOC000000000000000001"


def _li(
    ulid: str,
    canonical: str,
    value: float,
    *,
    page: int = 4,
    statement_kind: str = "pl",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    node: dict[str, Any] = {
        "ulid": ulid,
        "label": "LineItem",
        "canonical_ifrs": canonical,
        "reported_label": canonical,
        "value": value,
        "currency": "EUR",
        "statement_kind": statement_kind,
        "ifrs_confidence": 1.0,
        "source_document_ulid": DOC_ULID,
        "page": page,
        "extra": dict(extra or {}),
    }
    return node


def _footnote(ulid: str, text: str, *, target_ulid: str, page: int = 5) -> dict[str, Any]:
    return {
        "ulid": ulid,
        "label": "Footnote",
        "name": text[:80],
        "source_document_ulid": DOC_ULID,
        "page": page,
        "extra": {"text": text, "references": [target_ulid]},
    }


def _management(ulid: str, text: str, *, page: int = 2) -> dict[str, Any]:
    return {
        "ulid": ulid,
        "label": "ManagementStatement",
        "name": text[:80],
        "source_document_ulid": DOC_ULID,
        "page": page,
        "extra": {"text": text},
    }


def _qualifies(src: str, dst: str, quote: str) -> dict[str, Any]:
    return {"from": src, "to": dst, "type": "QUALIFIES", "quote": quote, "confidence": 0.85}


# ----------------------------------------------------------------- specialists


@pytest.fixture
def revenue_specialist() -> RevenueRecognitionSpecialist:
    return RevenueRecognitionSpecialist()


@pytest.fixture
def expense_specialist() -> ExpenseNormalisationSpecialist:
    return ExpenseNormalisationSpecialist()


@pytest.fixture
def working_capital_specialist() -> WorkingCapitalSpecialist:
    return WorkingCapitalSpecialist()


@pytest.fixture
def balance_sheet_specialist() -> BalanceSheetQualitySpecialist:
    return BalanceSheetQualitySpecialist()


@pytest.fixture
def management_specialist() -> ManagementIntegritySpecialist:
    return ManagementIntegritySpecialist()


# ----------------------------------------------------------------- registries


@pytest.fixture
def full_registry() -> InMemorySpecialistRegistry:
    return default_registry()


@pytest.fixture
def audit_bus() -> CapturingAuditBus:
    return CapturingAuditBus()


@pytest.fixture
def sqlite_checkpointer() -> Any:
    return _sqlite(path=":memory:")


@pytest.fixture
def full_runner(
    full_registry: InMemorySpecialistRegistry,
    audit_bus: CapturingAuditBus,
    sqlite_checkpointer: Any,
) -> AgentsRunner:
    return AgentsRunner(
        registry=full_registry,
        audit_bus=audit_bus,
        checkpointer=sqlite_checkpointer,
    )
