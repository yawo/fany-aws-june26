"""Screening mode policy (AGENTS_24 — "Top of My Funnel").

A partner screens ~50 targets to deep-dive ~10. Screening is not a new engine;
it is the existing pipeline with a document-count cap, the ``fast_extract`` LLM
tier, no DCF/LBO, and an honest "NOT FULL FDD" output. Two effects: Fany enters
the workflow at first contact, and the adjustment dataset (the moat) accumulates
at ~5x deal velocity.

This module is the pure policy — the single place that answers "what does
screening mode change?" — so the agents harness, billing, and output layer all
agree without duplicating the rules.
"""

from __future__ import annotations

from enum import StrEnum

SCREENING_DOC_CAP = 10
"""Screening analyses at most this many documents (teaser + a few years)."""

SCREENING_CREDIT_FRACTION = 0.1
"""A screening pass costs this fraction of a deal credit under a retainer."""

SCREENING_PRICE_CENTS = 75_000
"""Year-one cash price for a one-off screening (EUR 750, mid of the 500–1,000
band the plan names). The per-deal cash model; the retainer model bills the
:data:`SCREENING_CREDIT_FRACTION` instead."""


class DealMode(StrEnum):
    SCREENING = "screening"
    FULL = "full"


class ScreeningPolicy:
    """Answers the mode-dependent questions in one place."""

    def __init__(self, mode: DealMode) -> None:
        self.mode = mode

    @property
    def is_screening(self) -> bool:
        return self.mode is DealMode.SCREENING

    @property
    def max_documents(self) -> int | None:
        """Document cap, or None for uncapped (full)."""
        return SCREENING_DOC_CAP if self.is_screening else None

    @property
    def llm_category(self) -> str:
        """Which LLM tier the specialists run in."""
        return "fast_extract" if self.is_screening else "judgment"

    @property
    def run_financial_models(self) -> bool:
        """Screening skips DCF/LBO — it is a red-flag scan, not a valuation."""
        return not self.is_screening

    @property
    def deal_credit_fraction(self) -> float:
        """A screening consumes 0.1 of a deal credit under retainers; full = 1.0."""
        return SCREENING_CREDIT_FRACTION if self.is_screening else 1.0

    @staticmethod
    def upgrade_credit_fraction() -> float:
        """Net credit cost of upgrading a screened deal to full.

        The screening pass already consumed :data:`SCREENING_CREDIT_FRACTION`;
        crediting it back means a screened→full deal pays exactly 1.0 in total,
        not 1.1. This is the plan's "upgrade credit note" (AGENTS_24 §4).
        """
        return round(1.0 - SCREENING_CREDIT_FRACTION, 2)

    def cap_documents(self, document_ids: list[str]) -> list[str]:
        """Trim a document set to the cap (screening) or return it unchanged."""
        cap = self.max_documents
        return document_ids[:cap] if cap is not None else document_ids


__all__ = [
    "DealMode",
    "SCREENING_CREDIT_FRACTION",
    "SCREENING_DOC_CAP",
    "SCREENING_PRICE_CENTS",
    "ScreeningPolicy",
]
