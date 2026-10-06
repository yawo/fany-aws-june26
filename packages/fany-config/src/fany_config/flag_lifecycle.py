"""Flag lifecycle contract (AGENTS_22 — "From Flags to Fieldwork").

A red flag is not a deliverable; it is homework. This contract carries the
mutable lifecycle overlay on top of the run-produced :class:`FlagLine`:
``open -> assigned -> in_review -> resolved(confirmed | rejected | priced_in)``,
with assignee, resolution note, and timestamps. Status changes emit audit
envelopes; a ``rejected`` resolution *is* rule feedback (AGENTS_04), so one
mechanism serves two products.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from fany_config.feedback import RejectionReason


class FlagStatus(StrEnum):
    """Closed vocabulary for a flag's lifecycle state."""

    OPEN = "open"
    ASSIGNED = "assigned"
    IN_REVIEW = "in_review"
    RESOLVED_CONFIRMED = "resolved_confirmed"
    RESOLVED_REJECTED = "resolved_rejected"
    RESOLVED_PRICED_IN = "resolved_priced_in"

    @property
    def is_resolved(self) -> bool:
        return self in {
            FlagStatus.RESOLVED_CONFIRMED,
            FlagStatus.RESOLVED_REJECTED,
            FlagStatus.RESOLVED_PRICED_IN,
        }


class FlagState(BaseModel):
    """Current lifecycle state of one flag (keyed by ``flag_id``)."""

    flag_id: str
    deal_id: str
    status: FlagStatus = FlagStatus.OPEN
    assignee: str | None = None
    resolution_note: str | None = None
    resolved_at: str | None = None
    updated_at: str


class FlagStatusUpdate(BaseModel):
    """Request body for ``PUT /deals/{deal_id}/flags/{flag_id}/status``."""

    status: FlagStatus
    analyst_id: str = Field(..., description="Who is changing the status (audit + feedback).")
    assignee: str | None = None
    resolution_note: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    rejection_reason: RejectionReason | None = None

    @model_validator(mode="after")
    def _rejection_needs_reason(self) -> FlagStatusUpdate:
        # A rejection becomes rule feedback; it must say whether the input was
        # misread or the judgment was wrong (REVIEW_OPUS_OCT H3).
        if self.status is FlagStatus.RESOLVED_REJECTED and self.rejection_reason is None:
            raise ValueError("resolved_rejected requires rejection_reason")
        return self


__all__ = ["FlagState", "FlagStatus", "FlagStatusUpdate"]
