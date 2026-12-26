"""Shared due-diligence contracts (DD_SKILL_PLAN Milestone 1).

Dependency-light Pydantic models shared by agents, portal, models and output
so every service validates the same diligence request/result envelope without
cross-service imports. This module must never import service-layer packages.

Design rules (plan §3/§4):
- ``diligence`` is additive and separate from the billing ``mode`` field.
- Every factual finding carries source refs, or is explicitly labelled
  assumption / not assessed. Monetary amounts require an explicit currency.
- CDD source grades (S1-S4) and FDD support grades (A-D) stay distinct;
  conclusion confidence is a separate field again.
- Old payloads lacking diligence fields remain readable (all new fields are
  optional with defaults).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from fany_config.ids import ULID, new_id
from fany_config.reconciliation import ReconciliationAssessment

DILIGENCE_SCHEMA_VERSION = "1.0"
DILIGENCE_WORKFLOW_VERSION = "dd-0.1"


def _now() -> datetime:
    return datetime.now(UTC)


class DiligenceWorkflow(StrEnum):
    FINANCIAL_DD = "financial_dd"
    FULL_DD = "full_dd"


class WorkstreamId(StrEnum):
    DATA_ROOM = "data_room"
    FINANCIAL_DD = "financial_dd"
    COMMERCIAL_DD = "commercial_dd"
    LBO_REVIEW = "lbo_review"
    SPA_REVIEW = "spa_review"


class DiligencePerspective(StrEnum):
    BUY_SIDE = "buy_side"
    SELL_SIDE = "sell_side"
    LENDER = "lender"


class StageStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETE = "complete"
    PARTIAL = "partial"
    BLOCKED = "blocked"
    FAILED = "failed"
    SKIPPED = "skipped"


class FindingStatus(StrEnum):
    PROPOSED = "proposed"
    IN_REVIEW = "in_review"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    DISPUTED = "disputed"
    NOT_ASSESSED = "not_assessed"


class SourceKind(StrEnum):
    DOCUMENT = "document"
    EXTERNAL = "external"
    ASSUMPTION = "assumption"
    SYSTEM = "system"


class PriceDestination(StrEnum):
    EBITDA_ADJUSTMENT = "ebitda_adjustment"
    NET_DEBT = "net_debt"
    WORKING_CAPITAL = "working_capital"
    INDEMNITY = "indemnity"
    WARRANTY = "warranty"
    MONITOR = "monitor"
    NOT_ASSESSED = "not_assessed"


class FddSupportGrade(StrEnum):
    """FDD evidence support grade (A strongest .. D weakest)."""

    A = "A"
    B = "B"
    C = "C"
    D = "D"


class CddSourceGrade(StrEnum):
    """CDD source grade (S1 primary .. S4 unverified). Distinct from FDD."""

    S1 = "S1"
    S2 = "S2"
    S3 = "S3"
    S4 = "S4"


class OpenItemStatus(StrEnum):
    OPEN = "open"
    REQUESTED = "requested"
    RECEIVED = "received"
    CLOSED = "closed"
    NOT_ASSESSED = "not_assessed"


class ConclusionStatus(StrEnum):
    NOT_ASSESSED = "not_assessed"
    PARTIAL = "partial"
    SUPPORTED = "supported"


class MaterialityContext(BaseModel):
    amount: float | None = Field(default=None, ge=0)
    percent_ebitda: float | None = Field(default=None, ge=0, le=1)


class DiligenceContext(BaseModel):
    """Typed engagement context, snapshotted into the run at creation."""

    perspective: DiligencePerspective = DiligencePerspective.BUY_SIDE
    transaction_type: str = "acquisition"
    currency: str | None = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    accounting_framework: str | None = "IFRS"
    periods: list[str] = Field(default_factory=list)
    deal_multiple: float | None = Field(default=None, gt=0)
    enterprise_value: float | None = Field(default=None, ge=0)
    materiality: MaterialityContext = Field(default_factory=MaterialityContext)
    investment_thesis: str | None = None


class DiligenceRequest(BaseModel):
    """Additive ``diligence`` request object (plan §4.1).

    Omitted entirely = legacy behaviour. Unsupported workstream IDs fail
    validation here, before any execution or billing policy is touched.
    """

    workflow: DiligenceWorkflow = DiligenceWorkflow.FINANCIAL_DD
    workstreams: list[WorkstreamId] = Field(default_factory=list)
    context: DiligenceContext = Field(default_factory=DiligenceContext)

    @field_validator("workstreams")
    @classmethod
    def _unique_workstreams(cls, value: list[WorkstreamId]) -> list[WorkstreamId]:
        seen: list[WorkstreamId] = []
        for item in value:
            if item not in seen:
                seen.append(item)
        return seen


class DiligenceSourceRef(BaseModel):
    """One provenance pointer for a finding (plan §4.3)."""

    id: ULID = Field(default_factory=new_id)
    kind: SourceKind
    label: str | None = None
    document_id: str | None = None
    page: int | None = Field(default=None, ge=1)
    sheet: str | None = None
    cell_range: str | None = None
    external_url: str | None = None
    external_title: str | None = None
    publisher: str | None = None
    published_on: date | None = None
    retrieved_on: date | None = None
    extraction_method: str | None = None
    quote_hash: str | None = None
    fdd_grade: FddSupportGrade | None = None
    cdd_grade: CddSourceGrade | None = None
    reviewer_status: str | None = None

    @model_validator(mode="after")
    def _check_provenance(self) -> DiligenceSourceRef:
        if self.kind is SourceKind.DOCUMENT:
            if not self.document_id:
                raise ValueError("document source ref requires document_id")
            if self.page is None and not self.sheet:
                raise ValueError("document source ref requires page and/or sheet")
        elif self.kind is SourceKind.EXTERNAL:
            if not self.external_url or not self.external_title:
                raise ValueError("external source ref requires external_url and external_title")
            if self.published_on is None or self.retrieved_on is None:
                raise ValueError("external source ref requires published_on and retrieved_on")
        elif self.kind is SourceKind.ASSUMPTION:
            if not self.label:
                raise ValueError("assumption source ref requires an explicit label")
            if self.document_id or self.external_url:
                raise ValueError("assumption must not masquerade as document/external evidence")
        elif self.kind is SourceKind.SYSTEM:
            if not self.label and not self.document_id:
                raise ValueError("system source ref requires a label or document_id")
        return self


class DiligenceFinding(BaseModel):
    """One sourced, reviewable finding in the FDD register (plan §4.3)."""

    id: ULID = Field(default_factory=new_id)
    deal_id: str
    run_id: str
    workstream: WorkstreamId = WorkstreamId.FINANCIAL_DD
    category: str = "unclassified"
    title: str
    description: str = ""
    metric: str | None = None
    period: str | None = None
    entity: str | None = None
    amount: float | None = None
    amount_low: float | None = None
    amount_high: float | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    support_grade: FddSupportGrade | None = None
    cdd_grade: CddSourceGrade | None = None
    confidence: float = Field(default=0.0, ge=0, le=1)
    status: FindingStatus = FindingStatus.PROPOSED
    price_destination: PriceDestination = PriceDestination.NOT_ASSESSED
    price_impact_amount: float | None = None
    price_impact_status: str = "not_assessed"  # assessed | not_assessed
    is_material: bool | None = None
    rationale: str = ""
    source_refs: list[DiligenceSourceRef] = Field(default_factory=list)
    related_adjustment_ulids: list[str] = Field(default_factory=list)
    related_flag_ulids: list[str] = Field(default_factory=list)
    rule_id: str | None = None
    rule_version: str | None = None
    agent_name: str | None = None
    reviewer: str | None = None
    reviewer_note: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)

    @model_validator(mode="after")
    def _check_amounts_and_status(self) -> DiligenceFinding:
        monetary = (self.amount, self.amount_low, self.amount_high, self.price_impact_amount)
        if any(v is not None for v in monetary) and not self.currency:
            raise ValueError("monetary finding amounts require an explicit currency")
        if (
            self.amount_low is not None
            and self.amount_high is not None
            and self.amount_low > self.amount_high
        ):
            raise ValueError("amount_low must not exceed amount_high")
        if self.status is FindingStatus.ACCEPTED:
            if not self.rationale.strip() and not (self.reviewer_note or "").strip():
                raise ValueError("accepted finding requires a rationale or reviewer note")
            if not self.source_refs:
                raise ValueError("accepted finding requires source refs")
        if self.price_impact_amount is not None and self.price_impact_status != "assessed":
            raise ValueError("price_impact_amount requires price_impact_status='assessed'")
        return self


class OpenItem(BaseModel):
    """Missing document/data/decision that blocks or weakens a workstream."""

    id: ULID = Field(default_factory=new_id)
    title: str
    why_it_matters: str = ""
    owner: str | None = None
    blocking_workstreams: list[WorkstreamId] = Field(default_factory=list)
    status: OpenItemStatus = OpenItemStatus.OPEN
    related_finding_ids: list[str] = Field(default_factory=list)
    related_source_ref_ids: list[str] = Field(default_factory=list)


class DiligenceStage(BaseModel):
    stage_id: str
    workstream: WorkstreamId
    status: StageStatus = StageStatus.PENDING
    started_at: datetime | None = None
    finished_at: datetime | None = None
    reason: str | None = None
    evidence_count: int = Field(default=0, ge=0)
    result_count: int = Field(default=0, ge=0)
    skill_id: str | None = None
    skill_version: str | None = None


class WorkstreamResult(BaseModel):
    workstream: WorkstreamId
    skill_id: str
    skill_version: str
    status: StageStatus
    prerequisites: list[str] = Field(default_factory=list)
    outputs: dict[str, Any] = Field(default_factory=dict)
    prompt_template_version: str | None = None


class DiligenceResult(BaseModel):
    """Versioned result envelope persisted with the run (plan §4.2/§4.4)."""

    schema_version: str = DILIGENCE_SCHEMA_VERSION
    workflow: DiligenceWorkflow = DiligenceWorkflow.FINANCIAL_DD
    workflow_version: str = DILIGENCE_WORKFLOW_VERSION
    selected_workstreams: list[WorkstreamId] = Field(default_factory=list)
    context_snapshot: DiligenceContext = Field(default_factory=DiligenceContext)
    stages: list[DiligenceStage] = Field(default_factory=list)
    findings: list[DiligenceFinding] = Field(default_factory=list)
    open_items: list[OpenItem] = Field(default_factory=list)
    workstream_results: list[WorkstreamResult] = Field(default_factory=list)
    conclusion_status: ConclusionStatus = ConclusionStatus.NOT_ASSESSED
    ingestion_assessment: dict[str, Any] | None = None
    # M7: typed deterministic reconciliation verdict; None = not assessed
    # (legacy runs and runs without workbook reconciliation).
    reconciliation_assessment: ReconciliationAssessment | None = None
    commercial_case: dict[str, Any] | None = None
    model_assessment: dict[str, Any] | None = None
    spa_issues: list[dict[str, Any]] | None = None
    generated_at: datetime = Field(default_factory=_now)


__all__ = [
    "DILIGENCE_SCHEMA_VERSION",
    "DILIGENCE_WORKFLOW_VERSION",
    "CddSourceGrade",
    "ConclusionStatus",
    "DiligenceContext",
    "DiligenceFinding",
    "DiligencePerspective",
    "DiligenceRequest",
    "DiligenceResult",
    "DiligenceSourceRef",
    "DiligenceStage",
    "DiligenceWorkflow",
    "FddSupportGrade",
    "FindingStatus",
    "MaterialityContext",
    "OpenItem",
    "OpenItemStatus",
    "PriceDestination",
    "SourceKind",
    "StageStatus",
    "WorkstreamId",
    "WorkstreamResult",
]
