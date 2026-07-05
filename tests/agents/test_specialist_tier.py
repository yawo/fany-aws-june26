"""AGENTS_24: a screening run routes every specialist LLM call to the fast tier.

The policy's ``fast_extract`` category rides the context (`test_screening_run`
proves it reaches the specialist); this proves the specialist *uses* it — so a
screen is actually cheaper, not just document-capped.
"""

from __future__ import annotations

from typing import Any

from fany_agents.protocol import Adjustment, Flag
from fany_agents.specialists.base import BaseSpecialist


class _JudgingSpecialist(BaseSpecialist):
    name = "judging"
    judgment_category = "judgment"

    def analyse(
        self, *, deal_id, graph_slice, rule_adjustments, rule_flags, context
    ) -> tuple[list[Adjustment], list[Flag], float]:
        self.judge(prompt="why?")  # uses the default judgment_category...
        self.judge(prompt="critical?", category="critical_flag")  # ...or an explicit one
        return [], [], 0.5


def _run_capturing(tier: str | None) -> list[str]:
    seen: list[str] = []

    def judgment_fn(category: str, messages: list[dict[str, str]]) -> str:
        seen.append(category)
        return "ok"

    ctx: dict[str, Any] = {"llm_category": tier} if tier else {}
    _JudgingSpecialist(judgment_fn=judgment_fn).run(
        deal_id="d", graph_slice={}, rule_adjustments=[], rule_flags=[], context=ctx
    )
    return seen


def test_screening_routes_all_judgment_to_fast_extract() -> None:
    # Both calls collapse to the fast tier under screening, regardless of the
    # category the specialist asked for.
    assert _run_capturing("fast_extract") == ["fast_extract", "fast_extract"]


def test_full_run_preserves_per_call_categories() -> None:
    # A full deal keeps the specialist's own routing (judgment / critical_flag).
    assert _run_capturing("judgment") == ["judgment", "critical_flag"]
    assert _run_capturing(None) == ["judgment", "critical_flag"]
