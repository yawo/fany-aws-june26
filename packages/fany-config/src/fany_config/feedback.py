"""Feedback contract owned by AGENTS_08 (published here so AGENTS_04 can import).

The practitioner feedback loop (PRD Moat 2 + AGENTS_08 scope):
    POST /feedback  -> writes a :class:`FeedbackRecord` (auditable: who, when,
                      reason), publishes ``feedback.received`` to the Redis
                      stream consumed by AGENTS_04, and writes its own audit
                      row so the feedback itself is part of the trail.

AGENTS_04 subscribes to the stream and stages a new pending rule version
without a direct HTTP call from AGENTS_08 (docs/history/EXEC.md Wave 4 bidirectional rule).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator

from fany_config.ids import ULID, new_id


class FeedbackDecision(StrEnum):
    """Practitioner verdict on a rule firing / adjustment / flag."""

    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    MODIFIED = "modified"


class RejectionReason(StrEnum):
    """Why an analyst rejected an output (REVIEW_OPUS_OCT H3).

    ``extraction_error``: the input was misread (a note number taken for an
    amount, a wrong period) — the rule may be fine, so the row must neither
    stage a new rule version nor enter the training export.
    ``judgment_disagreement``: the input was right and the call was wrong —
    the signal the rules and the fine-tune learn from.
    """

    EXTRACTION_ERROR = "extraction_error"
    JUDGMENT_DISAGREEMENT = "judgment_disagreement"


class FeedbackRequest(BaseModel):
    """Request body for ``POST /feedback`` (AGENTS_08 owns the endpoint).

    Carries enough to both publish ``feedback.received`` (consumed by AGENTS_04)
    and write an auditable feedback row. ``target_ulid`` is the entity the
    feedback is about (an ``Adjustment.ulid`` or ``Flag.ulid``); ``rule_id`` +
    ``rule_version`` are optional because feedback can also target a pure
    extraction decision.
    """

    target_ulid: str = Field(..., description="ULID of the entity being validated.")
    decision: FeedbackDecision
    reason: str = Field(..., min_length=1, description="Mandatory analyst rationale.")
    analyst_id: str
    deal_id: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    modified_payload: dict[str, Any] | None = Field(
        default=None,
        description="Modified condition/action payload when decision=modified.",
    )
    rejection_reason: RejectionReason | None = Field(
        default=None, description="Required when decision=rejected (see RejectionReason)."
    )

    @model_validator(mode="after")
    def _check_modified_has_payload(self) -> FeedbackRequest:
        if self.decision is FeedbackDecision.MODIFIED and not self.modified_payload:
            raise ValueError("decision=modified requires modified_payload")
        if self.decision is FeedbackDecision.REJECTED and self.rejection_reason is None:
            raise ValueError(
                "decision=rejected requires rejection_reason "
                "(extraction_error | judgment_disagreement)"
            )
        return self


class FeedbackRecord(BaseModel):
    """Persisted feedback entry (auditable: who, when, reason, decision)."""

    ulid: ULID = Field(default_factory=new_id)
    target_ulid: str
    decision: FeedbackDecision
    reason: str
    analyst_id: str
    deal_id: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    ts: str = Field(..., description="ISO-8601 UTC timestamp.")
    new_rule_version: str | None = Field(
        default=None,
        description="Set when AGENTS_04 stages a new pending rule version.",
    )
    status: str = Field(
        default="pending",
        description="pending | processed | superseded (review queue state).",
    )
    rejection_reason: RejectionReason | None = None


__all__ = ["FeedbackDecision", "FeedbackRecord", "FeedbackRequest", "RejectionReason"]
