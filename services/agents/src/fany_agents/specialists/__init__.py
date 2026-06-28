"""Specialist accounting agents (AGENTS_06).

Five PRD-mandated specialists that run inside the AGENTS_05 harness. Each
implements :class:`fany_agents.protocol.SpecialistAgent`, consumes a graph
slice + the rule outputs (``Adjustment[]`` + ``Flag[]``) for one deal, and
returns an evidence-backed :class:`AgentResult` (intermediate output; the
harness ``finalise`` node aggregates into ``AdjustedFinancials``).

Specialists:
    - RevenueRecognitionSpecialist     — booking policies, milestone billing,
      channel stuffing, related-party revenues.
    - ExpenseNormalisationSpecialist    — one-off items, D&A policy, IFRS 16
      leases, R&D capitalisation vs expensing.
    - WorkingCapitalSpecialist          — DSO/DIO/DPO trends, factoring,
      covenant manipulation.
    - BalanceSheetQualitySpecialist     — goodwill impairment, asset valuation,
      off-balance-sheet exposures.
    - ManagementIntegritySpecialist     — narrative vs numbers, auditor change,
      related-party flags.

Each specialist:
- prefers rule-driven detection (AGENTS_04) over free-form LLM judgment;
- cites graph entity ULIDs + verbatim source quotes in every adjustment/flag;
- uses ``fany_llm`` with the PRD routing strategy (``judgment`` for anomaly
  reasoning, ``critical_flag`` only for the highest-stakes flags);
- is deterministic given fixed inputs + a seeded LLM (the prompt+response hash
  is recorded on the ``AgentResult.source_refs`` for reproducibility).
"""

from __future__ import annotations

from fany_agents.router import InMemorySpecialistRegistry
from fany_agents.specialists.balance_sheet import BalanceSheetQualitySpecialist
from fany_agents.specialists.base import (
    BaseSpecialist,
    JudgmentFn,
    edges,
    line_items,
    llm_judgment,
    node_extra,
    node_text,
    node_value,
    nodes_by_label,
    quote,
    related_nodes,
    source_refs,
)
from fany_agents.specialists.expense import ExpenseNormalisationSpecialist
from fany_agents.specialists.management import ManagementIntegritySpecialist
from fany_agents.specialists.revenue import RevenueRecognitionSpecialist
from fany_agents.specialists.working_capital import WorkingCapitalSpecialist

#: The five specialist names in the order AGENTS_06 lists them.
SPECIALIST_NAMES: tuple[str, ...] = (
    "revenue",
    "expense",
    "working_capital",
    "balance_sheet",
    "management",
)


def default_registry(
    *,
    judgment_fn: JudgmentFn | None = None,
    include: tuple[str, ...] | None = None,
) -> InMemorySpecialistRegistry:
    """Build a registry with all five specialists registered.

    ``judgment_fn`` is the optional ``fany_llm.chat_complete``-shaped callable
    injected into every specialist (production wires the real router; tests
    inject a deterministic stub). ``include`` restricts to a subset of
    :data:`SPECIALIST_NAMES` so a test can exercise one specialist in isolation
    without the others firing.
    """
    builders = {
        "revenue": RevenueRecognitionSpecialist,
        "expense": ExpenseNormalisationSpecialist,
        "working_capital": WorkingCapitalSpecialist,
        "balance_sheet": BalanceSheetQualitySpecialist,
        "management": ManagementIntegritySpecialist,
    }
    names = include if include is not None else SPECIALIST_NAMES
    registry = InMemorySpecialistRegistry()
    for name in names:
        builder = builders.get(name)
        if builder is None:
            continue
        registry.register(builder(judgment_fn=judgment_fn))
    return registry


__all__ = [
    "BalanceSheetQualitySpecialist",
    "BaseSpecialist",
    "ExpenseNormalisationSpecialist",
    "JudgmentFn",
    "ManagementIntegritySpecialist",
    "RevenueRecognitionSpecialist",
    "SPECIALIST_NAMES",
    "WorkingCapitalSpecialist",
    "default_registry",
    "edges",
    "line_items",
    "llm_judgment",
    "node_extra",
    "node_text",
    "node_value",
    "nodes_by_label",
    "quote",
    "related_nodes",
    "source_refs",
]
