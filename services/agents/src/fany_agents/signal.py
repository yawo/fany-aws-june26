"""Investment signal computation (AGENTS_05).

Derives a discrete PROCEED / CAUTION / DO_NOT_PROCEED signal from the
confidence aggregation and red-flag count. Used by the portal BFF to
render a go/no-go indicator on the deal dashboard.
"""

from __future__ import annotations

from enum import Enum


class InvestmentSignal(str, Enum):
    PROCEED = "PROCEED"
    CAUTION = "CAUTION"
    DO_NOT_PROCEED = "DO_NOT_PROCEED"


def compute_signal(confidence_scores: list[float], red_flags: int) -> InvestmentSignal:
    """Derive a signal from confidence scores and red-flag count.

    - PROCEED: avg confidence >= 0.7 and no red flags.
    - DO_NOT_PROCEED: avg confidence < 0.4 or red_flags >= 3.
    - CAUTION: otherwise.
    """
    # ponytail: no fancy stats — simple mean is good enough for a traffic light
    avg = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0.0

    if avg < 0.4 or red_flags >= 3:
        return InvestmentSignal.DO_NOT_PROCEED
    if avg >= 0.7 and red_flags == 0:
        return InvestmentSignal.PROCEED
    return InvestmentSignal.CAUTION


__all__ = ["InvestmentSignal", "compute_signal"]
