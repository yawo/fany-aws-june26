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
from fany_config.feedback import (
    FeedbackDecision,
    FeedbackRecord,
    FeedbackRequest,
)
from fany_config.ids import ULID, new_id
from fany_config.provenance import ProvenanceNode, ProvenanceTrace
from fany_config.secrets import EnvSecretProvider, SecretProvider
from fany_config.settings import LLM_CATEGORIES, LLMCategorySettings, Settings, get_settings
from fany_config.storage import Storage

__all__ = [
    "AUDIT_SCHEMA_VERSION",
    "AdjustedFinancials",
    "AdjustmentLine",
    "AnonymiseFinding",
    "AnonymiseRequest",
    "AnonymiseResponse",
    "AuditEnvelope",
    "AuditEvent",
    "AuditEventType",
    "EnvSecretProvider",
    "FeedbackDecision",
    "FeedbackRecord",
    "FeedbackRequest",
    "FlagLine",
    "LLM_CATEGORIES",
    "LLMCategorySettings",
    "PageProvenance",
    "ProvenanceNode",
    "ProvenanceTrace",
    "ReportedFinancials",
    "SecretProvider",
    "Settings",
    "Storage",
    "ULID",
    "get_settings",
    "new_id",
]
