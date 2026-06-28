"""SpecialistAgent protocol + AgentResult contract (AGENTS_05).

The protocol AGENTS_06 implements. A specialist consumes a graph slice + the
rule outputs (``Adjustment[]`` + ``Flag[]``) for one deal and returns an
``AgentResult`` with its own proposed adjustments/flags/confidence/rationale.

Specialists produce ``AgentResult`` (intermediate output); they do NOT produce
:class:`fany_config.AdjustedFinancials`. The harness ``finalise`` node
aggregates every ``AgentResult`` into that canonical contract (AGENTS_05 owns
the contract + the aggregation).
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from fany_config.ids import ULID, new_id
from pydantic import BaseModel, Field


class Adjustment(BaseModel):
    """A specialist-proposed adjustment (mirrors the rules Adjustment contract).

    Specialists cite graph entity ULIDs + rule context in ``source_refs``; the
    harness carries these into the audit trail (AGENTS_08).
    """

    ulid: ULID = Field(default_factory=new_id)
    line_item_ulid: str
    delta_amount: float
    rationale: str
    confidence: float
    ifrs_ref: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    source_refs: list[str] = Field(default_factory=list)
    impact_estimate: float | None = None


class Flag(BaseModel):
    """A specialist-proposed flag (mirrors the rules Flag contract)."""

    ulid: ULID = Field(default_factory=new_id)
    target_ulid: str
    category: str
    materiality: str
    confidence: float
    recommended_verification: str
    ifrs_ref: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    source_refs: list[str] = Field(default_factory=list)


class AgentResult(BaseModel):
    """Intermediate output produced by one specialist agent (AGENTS_06).

    Specialists return this; the harness ``finalise`` node aggregates every
    ``AgentResult`` into the canonical ``AdjustedFinancials`` contract.
    """

    agent_name: str
    adjustments: list[Adjustment] = Field(default_factory=list)
    flags: list[Flag] = Field(default_factory=list)
    confidence: float = Field(..., description="Self-reported confidence [0,1].")
    rationale: str = ""
    status: str = Field(
        default="ok",
        description="'ok' | 'partial' (ran but incomplete) | 'failed'.",
    )
    error: str | None = None
    source_refs: list[str] = Field(default_factory=list)


@runtime_checkable
class SpecialistAgent(Protocol):
    """Protocol AGENTS_06 implements.

    Input: a graph slice (the ``{"nodes": [...], "edges": [...]}`` shape from
    AGENTS_02's ``GET /graph/query``) + the rule outputs (``Adjustment[]`` +
    ``Flag[]`` from AGENTS_04, as plain dicts) + run context.

    Output: an :class:`AgentResult`. A specialist that fails must return an
    ``AgentResult`` with ``status="failed"`` and a populated ``error`` rather
    than raising, so a single specialist failing never crashes the run
    (AGENTS_05 implementation note: "Failures of a single specialist must not
    crash the run; mark partial + lower overall confidence").
    """

    name: str

    def run(
        self,
        *,
        deal_id: str,
        graph_slice: dict[str, Any],
        rule_adjustments: list[dict[str, Any]],
        rule_flags: list[dict[str, Any]],
        context: dict[str, Any] | None = None,
    ) -> AgentResult: ...


@runtime_checkable
class SpecialistRegistry(Protocol):
    """Lookup of specialists by name (used by the router dispatch node)."""

    def get(self, name: str) -> SpecialistAgent | None: ...

    def all(self) -> list[SpecialistAgent]: ...


__all__ = [
    "Adjustment",
    "AgentResult",
    "Flag",
    "SpecialistAgent",
    "SpecialistRegistry",
]
