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
    # M9: optional LBO review inputs; omitted = inputs assessed from the
    # run's adjusted financials + accepted findings only, gaps reported.
    model_inputs: ModelInputs | None = None
    # M10: optional commercial DD inputs; omitted = blocked/not assessed
    # with a request list, never invented research.
    commercial_inputs: CommercialInputs | None = None
    # M11: optional SPA mechanics inputs; omitted = term-sheet checklist.
    spa_inputs: SpaInputs | None = None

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


class ModelCase(StrEnum):
    """Named LBO assumption cases (M9). Sponsor/lender figures stay labelled."""

    SPONSOR = "sponsor"
    DILIGENCE = "diligence"
    LENDER = "lender"
    DOWNSIDE = "downside"


class InputOverride(BaseModel):
    """One recorded override of a model input value (M9 provenance)."""

    actor: str
    reason: str
    previous_value: float | None = None
    new_value: float
    at: datetime = Field(default_factory=_now)


class ModelInputProvenance(BaseModel):
    """Provenance envelope for one model input (plan M9.1).

    A value is either sourced (finding/document refs), an explicit labelled
    assumption, or a system-derived figure. It can never silently be a
    seller number relabelled as a diligence/lender input.
    """

    name: str
    value: float | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    period: str | None = None
    case: ModelCase = ModelCase.DILIGENCE
    source_kind: SourceKind = SourceKind.SYSTEM
    finding_id: str | None = None
    source_refs: list[DiligenceSourceRef] = Field(default_factory=list)
    support_grade: FddSupportGrade | None = None
    assumption_label: str | None = None
    override_history: list[InputOverride] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_provenance(self) -> ModelInputProvenance:
        if self.source_kind is SourceKind.ASSUMPTION and not self.assumption_label:
            raise ValueError("assumption model input requires an explicit assumption_label")
        if self.finding_id and not self.source_refs:
            raise ValueError("finding-sourced model input requires source refs")
        if self.value is not None and self.name in _MONETARY_MODEL_INPUTS and not self.currency:
            raise ValueError(f"monetary model input {self.name!r} requires an explicit currency")
        return self


_MONETARY_MODEL_INPUTS = frozenset(
    {"adjusted_ebitda", "net_debt", "nwc", "capex", "enterprise_value", "minimum_cash", "cash"}
)


class ModelInputs(BaseModel):
    """User-supplied LBO review inputs (additive request object, M9).

    Every field is optional: missing stays missing and is reported, never
    defaulted to seller figures. ``inputs`` carries reviewed schedules
    (net debt / NWC / capex / EBITDA) with provenance envelopes.
    """

    case: ModelCase = ModelCase.DILIGENCE
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    target_irr_hurdle: float | None = Field(default=None, ge=-1, le=5)
    entry_multiple: float | None = Field(default=None, gt=0)
    debt_pct: float | None = Field(default=None, ge=0, le=1)
    debt_rate: float | None = Field(default=None, ge=0, le=1)
    growth: float | None = Field(default=None, ge=-1, le=5)
    hold_years: int | None = Field(default=None, ge=1, le=15)
    fees: float | None = Field(default=None, ge=0)
    minimum_cash: float | None = Field(default=None, ge=0)
    sources: dict[str, float] = Field(default_factory=dict)
    uses: dict[str, float] = Field(default_factory=dict)
    inputs: list[ModelInputProvenance] = Field(default_factory=list)


class IntegrityCheckResult(BaseModel):
    check_id: str
    status: str  # pass | fail | not_assessed
    detail: str = ""
    expected: float | None = None
    actual: float | None = None


class SensitivityPoint(BaseModel):
    driver: str
    driver_value: float
    irr: float | None = None
    moic: float | None = None


class ModelAssessment(BaseModel):
    """LBO review verdict (M9): gating + provenance, not a second calculator.

    IRR/MOIC fields are populated only by the models service running the
    existing LBO engine; the agents workstream reports input readiness and
    the reliability gate, with ``irr``/``moic`` left ``None``.
    """

    status: str = "not_assessed"  # complete | partial | blocked | not_assessed
    case: ModelCase = ModelCase.DILIGENCE
    reliability_gate: str = "not_assessed"  # high | partial | low | not_assessed
    conditional: bool = False
    conditional_reasons: list[str] = Field(default_factory=list)
    inputs: list[ModelInputProvenance] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    integrity_checks: list[IntegrityCheckResult] = Field(default_factory=list)
    sensitivities: list[SensitivityPoint] = Field(default_factory=list)
    target_irr_hurdle: float | None = None
    hurdle_met: bool | None = None
    irr: float | None = None
    moic: float | None = None
    engine: str | None = None


class DriverStatus(StrEnum):
    SUPPORTED = "supported"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"
    NOT_ASSESSED = "not_assessed"


class PlanDriver(BaseModel):
    """One management plan driver with back-test + evidence (plan M10.1)."""

    id: ULID = Field(default_factory=new_id)
    name: str
    metric: str | None = None
    management_assumption: float | None = None
    historical_actual: float | None = None
    unit: str | None = None
    period: str | None = None
    forecast_case: str = "management"
    evidence_refs: list[DiligenceSourceRef] = Field(default_factory=list)
    reviewed: bool = False


class DriverAssessment(BaseModel):
    driver: PlanDriver
    status: DriverStatus = DriverStatus.NOT_ASSESSED
    backtest_variance_pct: float | None = None
    rationale: str = ""


class MarketClaim(BaseModel):
    """External market claim with S1-S4 grade and full dating (plan M10.2)."""

    id: ULID = Field(default_factory=new_id)
    claim: str
    value: float | None = None
    value_low: float | None = None
    value_high: float | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    unit: str | None = None
    geography: str
    definition: str
    grade: CddSourceGrade
    source_title: str
    source_url: str
    publisher: str | None = None
    published_on: date
    retrieved_on: date

    @model_validator(mode="after")
    def _check_dates_and_range(self) -> MarketClaim:
        if self.retrieved_on < self.published_on:
            raise ValueError("retrieved_on must not precede published_on")
        if (
            self.value_low is not None
            and self.value_high is not None
            and self.value_low > self.value_high
        ):
            raise ValueError("value_low must not exceed value_high")
        if any(v is not None for v in (self.value, self.value_low, self.value_high)) and not (
            self.currency or self.unit
        ):
            raise ValueError("quantified market claim requires currency or unit")
        return self


class CustomerEvidence(BaseModel):
    """Coded customer evidence, user-supplied or workflow-logged (M10.3).

    Anonymized IDs only: no names, no emails, no raw call notes.
    """

    id: ULID = Field(default_factory=new_id)
    anonymized_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")
    segment: str
    sample_method: str
    evidence_date: date
    kind: str = "reference_call"  # reference_call | survey | win_loss
    coded_summary: str = ""
    supplied_by: str = "user"  # user | workflow_logged
    audit_ref: str | None = None

    @model_validator(mode="after")
    def _check_supply(self) -> CustomerEvidence:
        if self.supplied_by not in ("user", "workflow_logged"):
            raise ValueError("supplied_by must be 'user' or 'workflow_logged'")
        if self.supplied_by == "workflow_logged" and not self.audit_ref:
            raise ValueError("workflow-logged customer evidence requires an audit_ref")
        return self


class BottomUpSegment(BaseModel):
    """One inspectable bottom-up market-size input set (plan M10.4)."""

    name: str
    accounts: float = Field(ge=0)
    penetration: float = Field(ge=0, le=1)
    annual_price: float = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    source_label: str


class CommercialInputs(BaseModel):
    """User-supplied commercial DD inputs (additive request object, M10).

    ``code_name`` is the only target reference ever allowed into an external
    query payload. ``research_performed`` may be true only with an audit
    reference proving a configured provider actually ran.
    """

    code_name: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _-]{1,63}$")
    target_revenue: float | None = Field(default=None, ge=0)
    target_revenue_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    target_revenue_period: str | None = None
    plan_drivers: list[PlanDriver] = Field(default_factory=list)
    market_claims: list[MarketClaim] = Field(default_factory=list)
    customer_evidence: list[CustomerEvidence] = Field(default_factory=list)
    bottom_up_segments: list[BottomUpSegment] = Field(default_factory=list)
    research_performed: bool = False
    research_audit_ref: str | None = None
    reviewed: bool = False
    reviewer: str | None = None

    @model_validator(mode="after")
    def _check_research_claim(self) -> CommercialInputs:
        if self.research_performed and not self.research_audit_ref:
            raise ValueError("research_performed requires a research_audit_ref")
        if self.reviewed and not self.reviewer:
            raise ValueError("reviewed commercial case requires a reviewer")
        if self.target_revenue is not None and not self.target_revenue_currency:
            raise ValueError("target_revenue requires an explicit currency")
        return self


class CommercialCase(BaseModel):
    """Commercial DD verdict (M10). Market size stays separate from revenue."""

    status: str = "not_assessed"  # complete | partial | blocked | not_assessed
    code_name: str | None = None
    drivers: list[DriverAssessment] = Field(default_factory=list)
    market_claims: list[MarketClaim] = Field(default_factory=list)
    stale_claim_ids: list[str] = Field(default_factory=list)
    customer_evidence: list[CustomerEvidence] = Field(default_factory=list)
    bottom_up_segments: list[BottomUpSegment] = Field(default_factory=list)
    bottom_up_total: float | None = None
    bottom_up_currency: str | None = None
    target_revenue: float | None = None
    target_revenue_currency: str | None = None
    target_revenue_period: str | None = None
    research_performed: bool = False
    reviewed: bool = False
    reviewer: str | None = None
    flows_to_fdd_lbo: bool = False


class SpaRouting(StrEnum):
    PRICE = "price"
    INDEMNITY = "indemnity"
    WARRANTY = "warranty"
    OPEN_QUESTION = "open_question"


class SpaPosition(BaseModel):
    finding_id: str
    seller_position: str | None = None
    buyer_position: str | None = None
    priority: str = "medium"  # high | medium | low


class MarketPracticeClaim(BaseModel):
    """Jurisdictional practice claim: dated source or counsel input only."""

    claim: str
    jurisdiction: str
    source_title: str | None = None
    source_url: str | None = None
    published_on: date | None = None
    counsel_confirmed_by: str | None = None

    @model_validator(mode="after")
    def _check_support(self) -> MarketPracticeClaim:
        dated_source = bool(self.source_title and self.published_on)
        if not dated_source and not self.counsel_confirmed_by:
            raise ValueError(
                "market practice claim requires a dated source or counsel confirmation"
            )
        return self


class SpaInputs(BaseModel):
    """SPA financial-mechanics inputs (additive request object, M11)."""

    side: DiligencePerspective | None = None
    jurisdiction: str | None = None
    price_mechanism: str | None = None  # locked_box | completion_accounts | earn_out | other
    client_priorities: list[str] = Field(default_factory=list)
    spa_source_refs: list[DiligenceSourceRef] = Field(default_factory=list)
    term_sheet_source_refs: list[DiligenceSourceRef] = Field(default_factory=list)
    accepted_findings: list[DiligenceFinding] = Field(default_factory=list)
    positions: list[SpaPosition] = Field(default_factory=list)
    market_practice_claims: list[MarketPracticeClaim] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_accepted_only(self) -> SpaInputs:
        bad = [str(f.id) for f in self.accepted_findings if f.status is not FindingStatus.ACCEPTED]
        if bad:
            raise ValueError(f"SPA issues require accepted findings only; not accepted: {bad}")
        return self


class SpaIssue(BaseModel):
    """One negotiation-support issue linked to a reviewed finding (M11.2)."""

    id: ULID = Field(default_factory=new_id)
    finding_id: str
    definition: str
    category: str = "other"  # net_debt | nwc | ebitda | other
    amount: float | None = None
    amount_low: float | None = None
    amount_high: float | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    period: str | None = None
    evidence_refs: list[DiligenceSourceRef] = Field(default_factory=list)
    # F3: evidence support grade (same A-D provenance semantics as FDD
    # findings). Additive/nullable: legacy payloads without it validate
    # as ungraded (rendered "—"), never guessed.
    support_grade: FddSupportGrade | None = None
    seller_position: str | None = None
    buyer_position: str | None = None
    mechanism: str | None = None
    priority: str = "medium"
    routing: SpaRouting = SpaRouting.OPEN_QUESTION
    counsel_question: str = ""

    @model_validator(mode="after")
    def _check_issue(self) -> SpaIssue:
        if not self.evidence_refs:
            raise ValueError("SPA issue requires evidence refs from its finding")
        if self.amount is not None and not self.currency:
            raise ValueError("quantified SPA issue requires an explicit currency")
        return self


class SpaAssessment(BaseModel):
    """SPA workstream verdict (M11): negotiation support, not legal advice."""

    status: str = "not_assessed"  # complete | partial | blocked | not_assessed
    level: str = "not_assessed"  # document_review | term_sheet | not_assessed
    label: str = "Negotiation support for counsel — not legal advice"
    side: str | None = None
    jurisdiction: str | None = None
    price_mechanism: str | None = None
    missing_inputs: list[str] = Field(default_factory=list)
    issues: list[SpaIssue] = Field(default_factory=list)
    double_count_checks: list[IntegrityCheckResult] = Field(default_factory=list)
    market_practice_claims: list[MarketPracticeClaim] = Field(default_factory=list)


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
    # M10: typed commercial case; None when commercial_dd absent.
    commercial_case: CommercialCase | None = None
    # M9: typed LBO gating/provenance verdict; None when lbo_review absent.
    model_assessment: ModelAssessment | None = None
    # M11: typed SPA assessment + issue register mirror; None when absent.
    spa_assessment: SpaAssessment | None = None
    spa_issues: list[SpaIssue] | None = None
    generated_at: datetime = Field(default_factory=_now)


# DiligenceRequest references ModelInputs (defined below it for source-ref
# ordering); resolve the forward reference now that all contracts exist.
DiligenceRequest.model_rebuild()

__all__ = [
    "DILIGENCE_SCHEMA_VERSION",
    "DILIGENCE_WORKFLOW_VERSION",
    "CddSourceGrade",
    "ConclusionStatus",
    "SpaRouting",
    "SpaPosition",
    "SpaIssue",
    "SpaInputs",
    "SpaAssessment",
    "MarketPracticeClaim",
    "PlanDriver",
    "MarketClaim",
    "DriverStatus",
    "DriverAssessment",
    "CustomerEvidence",
    "CommercialInputs",
    "CommercialCase",
    "BottomUpSegment",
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
    "InputOverride",
    "IntegrityCheckResult",
    "MaterialityContext",
    "ModelAssessment",
    "ModelCase",
    "ModelInputProvenance",
    "ModelInputs",
    "SensitivityPoint",
    "OpenItem",
    "OpenItemStatus",
    "PriceDestination",
    "SourceKind",
    "StageStatus",
    "WorkstreamId",
    "WorkstreamResult",
]
