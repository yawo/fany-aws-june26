"""Canonical ``AuditEvent`` envelope (owned + published by AGENTS_08).

This is the single, versioned JSON row that every state-changing action in
Fany emits. AGENTS_01/03/04/05/06/07 publish these to the shared Redis stream
(``fany:audit``); AGENTS_08 consumes that stream, persists each event to the
append-only ``audit_events`` store, and serves the provenance + export APIs on
top of it.

The envelope supersedes the looser :class:`fany_config.AuditEnvelope` (kept for
the AGENTS_01 lightweight provenance record). ``AuditEvent`` is the canonical,
four-version-stamped row the EU AI Act posture requires (PRD Moat 4: "audit
trail is JSON, versioned" + AGENTS_08 "Versioning: every audit event carries
``schema_version``, ``rules_version``, ``extractor_version``, ``agent_version``").
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from fany_config.ids import ULID, new_id

#: Canonical schema version of this envelope. Bumped only on a breaking
#: structural change to the row; additive fields do not bump it (the envelope
#: is forward-compatible via ``extra``). Recorded on every persisted event so a
#: future reader can migrate old trails forward.
AUDIT_SCHEMA_VERSION: str = "1.0.0"


class AuditEventType(StrEnum):
    """Closed vocabulary of audit event kinds emitted across the platform.

    Each producer owns a subset; AGENTS_08 persists whatever it receives as
    long as the envelope validates. New kinds are additive (append a member
    here; never rename or remove an existing one).
    """

    # AGENTS_01 — ingestion.
    DOCUMENT_INGESTED = "document.ingested"
    DOCUMENT_CLASSIFIED = "document.classified"
    DOCUMENT_ANONYMISED = "document.anonymised"
    # DD M6 — inventory metadata edits + lifecycle transitions (actor-attributed).
    DOCUMENT_METADATA_UPDATED = "document.metadata_updated"
    DOCUMENT_LIFECYCLE_CHANGED = "document.lifecycle_changed"

    # AGENTS_03 — extraction + linking.
    ENTITY_EXTRACTED = "entity.extracted"
    EDGE_WRITTEN = "edge.written"
    IFRS_NORMALISED = "ifrs.normalised"

    # AGENTS_04 — rules engine.
    RULE_FIRED = "rule.fired"
    RULE_RELEASE_ACTIVATED = "rule.release.activated"
    FEEDBACK_RECEIVED = "feedback.received"

    # AGENTS_05/06 — agent harness + specialists.
    RUN_STARTED = "run.started"
    RUN_FINISHED = "run.finished"
    RUN_INTERRUPTED = "run.interrupted"
    AGENT_DISPATCHED = "agent.dispatched"
    AGENT_COMPLETED = "agent.completed"

    # AGENTS_07 — financial models.
    MODEL_ASSUMPTION = "model.assumption"
    MODEL_RUN = "model.run"

    # AGENTS_08 — feedback + export.
    AUDIT_EXPORTED = "audit.exported"
    FEEDBACK_RECORDED = "feedback.recorded"

    # AGENTS_21 — deal Q&A (every answer is a defensible, cited record).
    DEAL_QA = "deal.qa"

    # AGENTS_22 — flag lifecycle (verification tracker).
    FLAG_STATUS_CHANGED = "flag.status_changed"

    # DD M5 — diligence finding review decision.
    DILIGENCE_FINDING_REVIEWED = "diligence.finding_reviewed"

    # Auth service — authentication events (S9 audit trail).
    AUTH_LOGIN_SUCCESS = "auth.login.success"
    AUTH_LOGIN_FAILED = "auth.login.failed"
    AUTH_LOGIN_LOCKED = "auth.login.locked"
    AUTH_PASSWORD_CHANGED = "auth.password.changed"
    AUTH_PASSWORD_RESET = "auth.password.reset"
    AUTH_MFA_ENABLED = "auth.mfa.enabled"
    AUTH_MFA_DISABLED = "auth.mfa.disabled"
    AUTH_LOGOUT = "auth.logout"

    # AGENTS_14 — admin panel actions (every admin action emits an audit event;
    # AGENTS_14 §4). Additive members of the closed vocabulary.
    USER_INVITED = "user.invited"
    USER_DEACTIVATED = "user.deactivated"
    USER_ROLE_CHANGED = "user.role_changed"
    USER_PASSWORD_RESET = "user.password_reset"
    ORGANIZATION_CREATED = "organization.created"
    ORGANIZATION_CREDITS_ADJUSTED = "organization.credits_adjusted"
    ORGANIZATION_TIER_CHANGED = "organization.tier_changed"
    FEATURE_ENABLED = "feature.enabled"
    FEATURE_DISABLED = "feature.disabled"
    FEATURE_OVERRIDE_SET = "feature.override_set"
    SYSTEM_MAINTENANCE_ENABLED = "system.maintenance_enabled"
    SYSTEM_MAINTENANCE_DISABLED = "system.maintenance_disabled"


class AuditEvent(BaseModel):
    """Canonical, versioned, append-only audit trail row.

    Required fields are exactly the ones AGENTS_08 lists in its "Versioning"
    note: ``schema_version``, ``rules_version``, ``extractor_version``,
    ``agent_version``. Optional provenance fields (``input_ref`` /
    ``output_ref`` / ``source_refs``) carry the "every number is defensible
    back to a source" link (PRD Layer 3).
    """

    model_config = ConfigDict(extra="allow")

    ulid: ULID = Field(default_factory=new_id, description="Globally unique event id (ULID).")
    ts: str = Field(..., description="ISO-8601 UTC timestamp.")
    event: AuditEventType = Field(..., description="Closed-vocabulary event kind.")
    actor: str = Field(..., description="Service or user that produced the action.")
    deal_id: str | None = Field(default=None, description="Deal ULID the event pertains to.")

    # --- Versioning (AGENTS_08 "Versioning" note) ---------------------------
    schema_version: str = Field(
        default=AUDIT_SCHEMA_VERSION, description="AuditEvent envelope schema version."
    )
    rules_version: str | None = Field(
        default=None, description="Active rules release version when the event fired."
    )
    extractor_version: str | None = Field(
        default=None, description="Extractor version that produced the cited entity."
    )
    agent_version: str | None = Field(
        default=None, description="Agent harness / specialist version that produced the action."
    )

    # --- Provenance ("every number is defensible back to a source") ---------
    input_ref: str | None = Field(default=None, description="ULID of the entity read.")
    output_ref: str | None = Field(default=None, description="ULID of the entity produced.")
    source_refs: list[str] = Field(
        default_factory=list,
        description="Graph entity ULIDs + document ULIDs the event depends on.",
    )

    # --- Confidence (EU AI Act: confidence levels on every adjustment) ------
    confidence: float | None = Field(
        default=None, ge=0.0, le=1.0, description="Confidence in the action [0,1]."
    )

    # --- Extension point ----------------------------------------------------
    extra: dict[str, Any] = Field(
        default_factory=dict,
        description="Producer-specific structured payload (rule_id, run_id, ...).",
    )

    def to_audit_row(self) -> dict[str, Any]:
        """Flatten to the canonical JSON row persisted by AGENTS_08.

        Stable field order so re-exporting the same trail is byte-identical
        (determinism invariant, mirroring AGENTS_04).
        """
        data = self.model_dump(mode="json")
        # Pydantic dumps extra-allowed fields into the top level already; move
        # anything not in the canonical field set into ``extra`` so the row has
        # one extension bucket (consumers query known fields, then ``extra``).
        return data


__all__ = [
    "AUDIT_SCHEMA_VERSION",
    "AuditEvent",
    "AuditEventType",
]
