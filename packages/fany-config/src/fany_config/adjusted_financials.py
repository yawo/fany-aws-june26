"""Adjusted-financials contract (owned by AGENTS_05, published for AGENTS_07/09).

This is the canonical output of the agent harness: the reported financials
fed in, the adjustments + flags proposed by the specialist agents, the
adjusted figures derived from them, an aggregate confidence, and the rule
versions that fed the run.

Specialist agents (AGENTS_06) do NOT produce :class:`AdjustedFinancials`
directly. They produce intermediate :class:`AgentResult` objects (defined in
``fany_agents.protocol``); the harness ``finalise`` node aggregates every
``AgentResult`` into this contract.

The contract lives in ``fany-config`` so AGENTS_07 (models) and AGENTS_09
(output) can import it without depending on the agents service.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from fany_config.ids import ULID, new_id


class ReportedFinancials(BaseModel):
    """The reported (pre-adjustment) financial snapshot fed into the harness.

    ``line_items`` mirrors the graph slice's ``LineItem`` nodes (ULID + value +
    canonical IFRS name) so the finalise node can recompute adjusted values
    per line item without re-reading the graph.
    """

    deal_id: str
    period: str | None = Field(
        default=None,
        description="Headline fiscal period the ebitda/revenue figures are for (e.g. '2018').",
    )
    ebitda: float | None = Field(default=None, description="Reported EBITDA, if known.")
    revenue: float | None = Field(default=None, description="Reported revenue, if known.")
    line_items: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Reported line items: {ulid, canonical_ifrs, value, ...}.",
    )


class AdjustmentLine(BaseModel):
    """One adjustment line in the adjusted-financials contract.

    Mirrors :class:`fany_rules.Adjustment` but is the canonical published
    contract: importable from ``fany_config`` with no dependency on the rules
    service. ``agent_name`` records which specialist proposed the adjustment
    (empty when the adjustment was carried straight from a rule output).
    """

    ulid: ULID = Field(default_factory=new_id)
    deal_id: str
    line_item_ulid: str
    delta_amount: float
    rationale: str
    confidence: float
    ifrs_ref: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    agent_name: str | None = None
    source_refs: list[str] = Field(default_factory=list)
    impact_estimate: float | None = None
    one_off: bool | None = Field(
        default=None,
        description=(
            "True when the adjustment is a non-recurring add-back. Structured "
            "so consumers (portfolio drift flags, memos) don't have to parse "
            "the free-text rationale; None = producer didn't classify."
        ),
    )

    def dedupe_key(self) -> tuple[str | None, str, str | None, str]:
        """Stable key used by the finalise node to drop duplicate adjustments.

        A resumed run may re-dispatch a specialist; the finalise node keeps the
        first adjustment per ``(agent, line item, rule, rationale)`` so the
        adjusted financials never double-count (resumability invariant).
        """
        return (self.agent_name, self.line_item_ulid, self.rule_id, self.rationale)


class FlagLine(BaseModel):
    """One flag line in the adjusted-financials contract."""

    ulid: ULID = Field(default_factory=new_id)
    deal_id: str
    target_ulid: str
    category: str
    materiality: str
    confidence: float
    recommended_verification: str
    ifrs_ref: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    agent_name: str | None = None
    source_refs: list[str] = Field(default_factory=list)

    def dedupe_key(self) -> tuple[str | None, str, str | None, str]:
        return (self.agent_name, self.target_ulid, self.rule_id, self.category)


class AdjustedFinancials(BaseModel):
    """Canonical adjusted-financials contract.

    Shape: ``{reported, adjustments[], adjusted, flags[], confidence,
    rule_versions[]}`` (AGENTS_05 scope). Published in ``fany-config`` so
    AGENTS_07/09 import it without depending on the agents service.
    """

    deal_id: str
    run_id: str
    status: str = Field(
        default="completed",
        description="'completed' | 'partial' | 'interrupted'.",
    )
    reported: ReportedFinancials
    adjustments: list[AdjustmentLine] = Field(default_factory=list)
    adjusted: ReportedFinancials
    flags: list[FlagLine] = Field(default_factory=list)
    confidence: float = Field(..., description="Aggregate run confidence [0,1].")
    rule_versions: list[str] = Field(
        default_factory=list,
        description="Distinct rule versions (release + per-rule) that fed the run.",
    )
    components: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Per-component confidence breakdown (EU AI Act explainability).",
    )

    def bridge_adjustments(self) -> list[AdjustmentLine]:
        """The adjustments that bridge reported to adjusted EBITDA (headline period).

        ``adjusted.ebitda == reported.ebitda + sum(delta)`` over exactly these
        (see :mod:`fany_config.financials`).
        """
        from fany_config.financials import bridge_adjustments

        return bridge_adjustments(self.reported.line_items, self.adjustments, self.reported.period)


__all__ = [
    "AdjustedFinancials",
    "AdjustmentLine",
    "FlagLine",
    "ReportedFinancials",
]
