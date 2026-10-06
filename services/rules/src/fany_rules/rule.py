"""Rule + release data models (AGENTS_04).

A rule is identified by the immutable pair ``(rule_id, rule_version)``. Rule
rows are never edited in place: a new version is a new row. Which version of a
rule is "active" is decided by the release it belongs to, not by the rule row
itself (see ``docs/rules_engine_versioning.md``).

The ``condition``/``action`` blocks use a small, frozen operator vocabulary
declared in ``fany_rules.operators`` and evaluated by ``fany_rules.evaluator``.
The DSL choice is documented in ``docs/rules_dsl_decision.md`` (M4 gate).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from fany_config import ULID, new_id
from pydantic import BaseModel, Field, model_validator


class RuleActionType(StrEnum):
    """What a rule produces when its condition holds."""

    ADJUSTMENT = "adjustment"
    FLAG = "flag"


class RuleStatus(StrEnum):
    """Lifecycle status of a rule version row."""

    DRAFT = "draft"  # staged via feedback, not yet in a release
    ACTIVE = "active"  # member of the active release
    SUPERSEDED = "superseded"  # replaced by a newer version in a newer release


class RuleSource(StrEnum):
    """Provenance of a rule (drives audit + EU AI Act transparency)."""

    CFI_BASE = "cfi-base"
    SEC = "sec"
    ESMA = "esma"
    FEEDBACK = "feedback"


class RuleAction(BaseModel):
    """What a rule emits when it fires.

    ``delta`` / ``impact_estimate`` are DSL expressions (operator dicts) so the
    evaluator computes them from the graph slice that matched, not from a
    constant baked into the manifest. ``confidence_weight`` is the rule's
    self-reported weight; the engine multiplies it by a data-quality signal
    (extractor confidence + source recency) to produce the final confidence
    recorded on the adjustment/flag + audit event.
    """

    type: RuleActionType
    target_line_item: str = Field(
        default="self",
        description="'self' = the line item the condition matched; otherwise a DSL expr.",
    )
    delta: dict[str, Any] | None = Field(
        default=None, description="DSL expr computing the adjustment delta_amount."
    )
    impact_estimate: dict[str, Any] | None = Field(
        default=None, description="DSL expr computing an impact estimate (optional)."
    )
    confidence_weight: float = Field(
        default=1.0, ge=0.0, le=1.0, description="Rule's self-reported weight [0,1]."
    )
    category: str | None = Field(
        default=None, description="Flag category (required when type=flag)."
    )
    materiality: str | None = Field(
        default=None,
        description="Flag materiality band (low|medium|high|critical).",
    )
    recommended_verification: str | None = Field(
        default=None,
        description="Concrete next step for the analyst (PRD red-flags requirement).",
    )


class Rule(BaseModel):
    """A versioned, immutable rule row.

    Stored verbatim (the YAML manifest *is* the rule of record for audit). The
    pair ``(id, version)`` is the unique key; ``active`` membership is decided
    by the release, not by this row.
    """

    id: str = Field(..., description="Stable dotted rule id, e.g. cfi.expense.add_back.one_off.")
    version: str = Field(..., description="Semver rule version, e.g. '1.0.0'.")
    name: str
    ifrs_ref: str = Field(..., description="Cited IFRS standard (IAS 1.99, IFRS 15, ...).")
    cfi_ref: str | None = None
    condition: dict[str, Any] = Field(
        ..., description="DSL operator tree evaluated against a graph slice."
    )
    action: RuleAction
    rationale: str = ""
    source: RuleSource = RuleSource.CFI_BASE
    status: RuleStatus = RuleStatus.DRAFT

    @model_validator(mode="after")
    def _check_flag_fields(self) -> Rule:
        # Flag actions must carry a category + recommended_verification so the
        # red-flags report requirement is satisfied structurally, not by
        # convention.
        if self.action.type is RuleActionType.FLAG:
            if not self.action.category:
                raise ValueError("flag action requires action.category")
            if not self.action.recommended_verification:
                raise ValueError("flag action requires action.recommended_verification")
        return self

    @property
    def key(self) -> tuple[str, str]:
        return (self.id, self.version)


class Adjustment(BaseModel):
    """A proposed financial adjustment emitted by a rule.

    Consumed by AGENTS_06 (adjusted financials) and AGENTS_09 (output). The
    rules engine never mutates financials directly; it only *proposes*.

    ``source_refs`` are the graph entity ULIDs the rule read (audit trail).
    """

    ulid: ULID = Field(default_factory=new_id)
    deal_id: str
    line_item_ulid: str
    rule_id: str
    rule_version: str
    delta_amount: float
    rationale: str
    confidence: float
    ifrs_ref: str
    source_refs: list[str] = Field(default_factory=list)
    impact_estimate: float | None = None


class Flag(BaseModel):
    """A non-financial flag emitted by a rule.

    Carries a materiality band + a concrete recommended verification step so the
    analyst knows what to do next (PRD red-flags report requirement).
    """

    ulid: ULID = Field(default_factory=new_id)
    deal_id: str
    target_ulid: str
    rule_id: str
    rule_version: str
    category: str
    materiality: str
    confidence: float
    recommended_verification: str
    source_refs: list[str] = Field(default_factory=list)


class FeedbackRequest(BaseModel):
    """Practitioner feedback on a rule firing (AGENTS_08 -> AGENTS_04)."""

    rule_id: str
    rule_version: str
    decision: str = Field(..., description="confirmed | rejected | modified")
    reason: str
    analyst_id: str
    deal_id: str | None = None
    modified_condition: dict[str, Any] | None = None
    modified_action: RuleAction | None = None
    rejection_reason: str | None = Field(
        default=None,
        description="extraction_error | judgment_disagreement (REVIEW_OPUS_OCT H3).",
    )

    @property
    def stages_new_version(self) -> bool:
        """A rejection caused by misread input says nothing about the rule."""
        if self.decision == "modified":
            return True
        return self.decision == "rejected" and self.rejection_reason != "extraction_error"


class FeedbackRecord(BaseModel):
    """A persisted feedback entry (auditable: who, when, reason, decision)."""

    ulid: ULID = Field(default_factory=new_id)
    rule_id: str
    rule_version: str
    decision: str
    reason: str
    analyst_id: str
    deal_id: str | None = None
    new_rule_version: str | None = Field(
        default=None,
        description="Set when decision stages a new pending rule version.",
    )
    ts: str
    rejection_reason: str | None = None


class Release(BaseModel):
    """A named, ordered set of ``(rule_id, rule_version)`` pairs.

    Exactly one release is ``active`` at a time. Releases are append-only;
    activating a new one flips the previous to ``superseded`` without deleting
    it (rollback always available + auditable).
    """

    version: str = Field(..., description="Release semver label, e.g. '1.4.0'.")
    rule_keys: list[tuple[str, str]] = Field(default_factory=list)
    active: bool = False
    created_ts: str
    notes: str | None = None
