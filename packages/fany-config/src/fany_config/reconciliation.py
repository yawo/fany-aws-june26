"""Deterministic reconciliation contracts (DD_SKILL_PLAN Milestone 7).

Shared, dependency-light models for normalized workbook records, versioned
account mappings, tie-out checks and the reliability assessment. Amounts are
``Decimal`` values serialized as strings so JSON round-trips never lose
precision to binary floats. This module must never import service packages.

Supported source format (M7, explicit claim): ``.xlsx`` workbooks in the one
declared shape parsed by ``fany_diligence.workbook`` (trial balance and/or
monthly P&L/BS sheets with declared currency and scale). ``.xls``/``.xlsm``
and every other layout are unsupported and surface as exceptions, never as
guessed extractions. Ageing, debt-schedule and cash tie-outs are deferred:
no source schemas exist for them yet, so they are not assessed here.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

RECONCILIATION_VERSION = "recon-v1"
MAPPING_VERSION = "map-v1"


class StatementKind(StrEnum):
    TB = "tb"
    PL = "pl"
    BS = "bs"


class RowType(StrEnum):
    DETAIL = "detail"
    TOTAL = "total"


class MappingStatus(StrEnum):
    MAPPED = "mapped"
    PENDING_REVIEW = "pending_review"
    UNMAPPED = "unmapped"


class CheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NOT_ASSESSED = "not_assessed"


class Reliability(StrEnum):
    HIGH = "high"
    PARTIAL = "partial"
    LOW = "low"
    NOT_ASSESSED = "not_assessed"


def _decimal_string(value: Any) -> Any:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"not a decimal amount: {value!r}") from exc
    if not parsed.is_finite():
        raise ValueError(f"amount must be finite: {value!r}")
    return format(parsed, "f")


class ReconciliationException(BaseModel):
    """One explicit parse/mapping/tie-out exception; never a silent fix."""

    kind: str
    message: str
    sheet: str | None = None
    cell_range: str | None = None
    record_id: str | None = None


class NormalizedRecord(BaseModel):
    """One normalized value traced to its workbook sheet/cell range.

    ``amount`` is the signed value in currency units (declared scale already
    applied deterministically); ``raw_text`` preserves the stated cells.
    For trial-balance rows ``amount = debit - credit`` with a missing side
    treated as zero only when the other side is present. Monthly P&L/BS
    values keep their stated sign: never sign-flipped or reclassified.
    """

    id: str
    document_id: str | None = None
    # F4: owning legal entity/perimeter label when declared (workbook
    # ``entity=`` metadata or stamped from inventory ``entity_name``).
    # Additive/nullable: legacy payloads validate with ``None`` (entity
    # not declared), never inferred from filename or content.
    entity: str | None = None
    document_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    sheet: str
    cell_range: str
    row: int = Field(ge=1)
    account_code: str | None = None
    account_label: str
    statement: StatementKind
    period: str | None = None
    period_kind: str = "monthly"  # monthly | annual | point
    row_type: RowType = RowType.DETAIL
    debit: str | None = None
    credit: str | None = None
    amount: str | None = None
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    scale: int = Field(gt=0)
    raw_text: str = ""

    @field_validator("debit", "credit", "amount", mode="before")
    @classmethod
    def _validate_amounts(cls, value: Any) -> Any:
        return _decimal_string(value)

    def amount_decimal(self) -> Decimal:
        return Decimal(self.amount) if self.amount is not None else Decimal(0)


class AccountMapping(BaseModel):
    """Versioned deterministic mapping for one normalized record."""

    record_id: str
    source_account_code: str | None = None
    source_account_label: str
    amount: str | None = None
    canonical: str | None = None
    category: str | None = None
    rule_id: str | None = None
    mapping_version: str = MAPPING_VERSION
    confidence: float = Field(default=0.0, ge=0, le=1)
    status: MappingStatus = MappingStatus.UNMAPPED
    reviewer: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def _validate_amount(cls, value: Any) -> Any:
        return _decimal_string(value)

    @model_validator(mode="after")
    def _check_canonical(self) -> AccountMapping:
        if self.canonical is not None:
            from fany_config.ifrs_vocabulary import emittable_canonicals

            vocabulary = emittable_canonicals()
            # An empty vocabulary means the taxonomy data is not installed
            # alongside the package; only validate when it is available.
            if vocabulary and self.canonical not in vocabulary:
                raise ValueError(f"canonical {self.canonical!r} not in IFRS vocabulary")
        if self.status is MappingStatus.MAPPED and not (self.canonical or self.category):
            raise ValueError("mapped status requires a canonical or category")
        return self


class TieOutCheck(BaseModel):
    """One deterministic tie-out with stored inputs, tolerance and outcome."""

    check_id: str
    kind: str
    period: str | None = None
    input_record_ids: list[str] = Field(default_factory=list)
    input_cell_refs: list[str] = Field(default_factory=list)
    tolerance_abs: str = "1"
    tolerance_rel: str = "0.001"
    left: str | None = None
    right: str | None = None
    difference: str | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    status: CheckStatus = CheckStatus.NOT_ASSESSED
    exception: str | None = None

    @field_validator("tolerance_abs", "tolerance_rel", "left", "right", "difference", mode="before")
    @classmethod
    def _validate_amounts(cls, value: Any) -> Any:
        return _decimal_string(value)


class ReconciliationAssessment(BaseModel):
    """Versioned reliability verdict (formula documented in fany_diligence).

    ``reliability`` is ``not_assessed`` only when no reconciliation was run;
    an attempted reconciliation with zero records is ``low``, never high.
    """

    version: str = RECONCILIATION_VERSION
    reliability: Reliability = Reliability.NOT_ASSESSED
    coverage: float = Field(default=0.0, ge=0, le=1)
    record_count: int = Field(default=0, ge=0)
    mapped_count: int = Field(default=0, ge=0)
    records: list[NormalizedRecord] = Field(default_factory=list)
    mappings: list[AccountMapping] = Field(default_factory=list)
    checks: list[TieOutCheck] = Field(default_factory=list)
    review_queue: list[AccountMapping] = Field(default_factory=list)
    exceptions: list[ReconciliationException] = Field(default_factory=list)
    missing_periods: list[str] = Field(default_factory=list)
    conditional: bool = False
    conditional_reasons: list[str] = Field(default_factory=list)


__all__ = [
    "MAPPING_VERSION",
    "RECONCILIATION_VERSION",
    "AccountMapping",
    "CheckStatus",
    "MappingStatus",
    "NormalizedRecord",
    "ReconciliationAssessment",
    "ReconciliationException",
    "Reliability",
    "RowType",
    "StatementKind",
    "TieOutCheck",
]
