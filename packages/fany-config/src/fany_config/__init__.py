"""fany-config: shared Pydantic settings, env validation, and contracts.

Public surface:
    Settings              — validated application settings, loaded from env/.env.
    get_settings          — cached accessor used by every other package.
    ULID                  — canonical id type for every entity in the system.
    new_id                — produce a fresh ULID string.
    SecretProvider        — protocol implemented by env/vault/aws backends.
    EnvSecretProvider     — dev fallback that reads from environment variables.
    Storage               — cloud-agnostic object storage protocol.
    AuditEnvelope         — canonical audit trail row (AGENTS_01 emits provenance).
    PageProvenance        — page-level provenance for extracted content.
    AdjustedFinancials   — canonical adjusted-financials contract (AGENTS_05).
    AdjustmentLine/FlagLine/ReportedFinancials — contract building blocks.
    AuditEvent/AuditEventType/AUDIT_SCHEMA_VERSION — AGENTS_08 envelope.
    FeedbackRequest/FeedbackRecord/FeedbackDecision — AGENTS_08 feedback.
    AnonymiseRequest/AnonymiseResponse/AnonymiseFinding — AGENTS_08 Presidio.
    ProvenanceTrace/ProvenanceNode — AGENTS_08 trace contract.
"""

from __future__ import annotations

from fany_config.adjusted_financials import (
    AdjustedFinancials,
    AdjustmentLine,
    FlagLine,
    ReportedFinancials,
)
from fany_config.analysis_diff import (
    AdjustmentChange,
    AnalysisDiff,
    MetricDelta,
    diff_analyses,
)
from fany_config.analysis_version import AnalysisVersion, document_set_hash, document_type_hashes
from fany_config.anonymise import (
    AnonymiseFinding,
    AnonymiseRequest,
    AnonymiseResponse,
)
from fany_config.audit_envelope import AuditEnvelope, PageProvenance
from fany_config.audit_event import (
    AUDIT_SCHEMA_VERSION,
    AuditEvent,
    AuditEventType,
)
from fany_config.benchmark import (
    BenchmarkDistribution,
    BenchmarkKey,
    BenchmarkSource,
    benchmark_observations,
    distribution,
    percentile_rank,
)
from fany_config.diligence import (
    DILIGENCE_SCHEMA_VERSION,
    DILIGENCE_WORKFLOW_VERSION,
    BottomUpSegment,
    CddSourceGrade,
    CommercialCase,
    CommercialInputs,
    ConclusionStatus,
    CustomerEvidence,
    DiligenceContext,
    DiligenceFinding,
    DiligencePerspective,
    DiligenceRequest,
    DiligenceResult,
    DiligenceSourceRef,
    DiligenceStage,
    DiligenceWorkflow,
    DriverAssessment,
    DriverStatus,
    FddSupportGrade,
    FindingStatus,
    InputOverride,
    IntegrityCheckResult,
    MarketClaim,
    MarketPracticeClaim,
    MaterialityContext,
    ModelAssessment,
    ModelCase,
    ModelInputProvenance,
    ModelInputs,
    OpenItem,
    OpenItemStatus,
    PlanDriver,
    PriceDestination,
    SensitivityPoint,
    SourceKind,
    SpaAssessment,
    SpaInputs,
    SpaIssue,
    SpaPosition,
    SpaRouting,
    StageStatus,
    WorkstreamId,
    WorkstreamResult,
)
from fany_config.feedback import (
    FeedbackDecision,
    FeedbackRecord,
    FeedbackRequest,
    RejectionReason,
)
from fany_config.flag_lifecycle import (
    FlagState,
    FlagStatus,
    FlagStatusUpdate,
)
from fany_config.ids import ULID, new_id
from fany_config.portfolio_pricing import (
    PORTFOLIO_MONITORING_PRICE_CENTS,
    monitoring_charge_cents,
    prorate_month,
)
from fany_config.provenance import (
    Evidence,
    EvidenceSourceRef,
    ProvenanceNode,
    ProvenanceTrace,
)
from fany_config.provider_slots import (
    PartialSlotError,
    ProviderSlot,
    SlotKind,
    auth_headers,
    capability_endpoint,
    is_azure_host,
    normalize_openai_base_url,
    slot_from_env,
)
from fany_config.reconciliation import (
    MAPPING_VERSION,
    RECONCILIATION_VERSION,
    AccountMapping,
    CheckStatus,
    MappingStatus,
    NormalizedRecord,
    ReconciliationAssessment,
    ReconciliationException,
    Reliability,
    RowType,
    StatementKind,
    TieOutCheck,
)
from fany_config.screening import (
    SCREENING_CREDIT_FRACTION,
    SCREENING_DOC_CAP,
    SCREENING_PRICE_CENTS,
    DealMode,
    ScreeningPolicy,
)
from fany_config.secrets import EnvSecretProvider, SecretProvider
from fany_config.settings import LLM_CATEGORIES, LLMCategorySettings, Settings, get_settings
from fany_config.storage import Storage
from fany_config.unit_economics import (
    QUOTE_MAX_CENTS,
    QUOTE_MIN_CENTS,
    gross_margin_pct,
    margin_guard_breached,
    quote_cents,
    reference_price_cents,
    usd_to_eur_cents,
)

__all__ = [
    "AUDIT_SCHEMA_VERSION",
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
    "OpenItem",
    "OpenItemStatus",
    "PriceDestination",
    "SensitivityPoint",
    "SourceKind",
    "StageStatus",
    "WorkstreamId",
    "WorkstreamResult",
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
    "AdjustedFinancials",
    "AdjustmentChange",
    "AdjustmentLine",
    "AnalysisDiff",
    "AnalysisVersion",
    "AnonymiseFinding",
    "AnonymiseRequest",
    "AnonymiseResponse",
    "AuditEnvelope",
    "AuditEvent",
    "AuditEventType",
    "SCREENING_CREDIT_FRACTION",
    "SCREENING_DOC_CAP",
    "SCREENING_PRICE_CENTS",
    "BenchmarkDistribution",
    "BenchmarkKey",
    "BenchmarkSource",
    "DealMode",
    "EnvSecretProvider",
    "FeedbackDecision",
    "FeedbackRecord",
    "FeedbackRequest",
    "FlagLine",
    "FlagState",
    "FlagStatus",
    "FlagStatusUpdate",
    "LLM_CATEGORIES",
    "PartialSlotError",
    "ProviderSlot",
    "SlotKind",
    "auth_headers",
    "capability_endpoint",
    "is_azure_host",
    "normalize_openai_base_url",
    "slot_from_env",
    "LLMCategorySettings",
    "MetricDelta",
    "PORTFOLIO_MONITORING_PRICE_CENTS",
    "QUOTE_MAX_CENTS",
    "QUOTE_MIN_CENTS",
    "PageProvenance",
    "Evidence",
    "EvidenceSourceRef",
    "ProvenanceNode",
    "ProvenanceTrace",
    "RejectionReason",
    "ReportedFinancials",
    "ScreeningPolicy",
    "SecretProvider",
    "Settings",
    "Storage",
    "ULID",
    "benchmark_observations",
    "diff_analyses",
    "distribution",
    "gross_margin_pct",
    "margin_guard_breached",
    "monitoring_charge_cents",
    "prorate_month",
    "quote_cents",
    "reference_price_cents",
    "usd_to_eur_cents",
    "document_set_hash",
    "document_type_hashes",
    "get_settings",
    "percentile_rank",
    "new_id",
]
