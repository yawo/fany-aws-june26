"""Thin document classifier.

Year-one classifier is rule-based with an optional LLM fallback via
``fany_llm``. The rule layer is deterministic and offline-testable; the LLM
fallback only runs when the rule layer is below the confidence threshold.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

#: Confidence threshold below which we fall back to the LLM or mark ``other``.
CONFIDENCE_THRESHOLD = 0.6

_RULES: list[tuple[str, re.Pattern[str], float]] = [
    (
        "annual_report",
        re.compile(
            r"\b(annual\s+report|rapport\s+annuel|jahresabschluss|comptes\s+annuels)\b", re.I
        ),
        0.9,
    ),
    (
        "interim",
        re.compile(r"\b(interim|half[-\s]?year|h1|h2|semi[-\s]?annual|quarterly)\b", re.I),
        0.85,
    ),
    (
        "management_letter",
        re.compile(r"\b(management\s+letter|lettre\s+de\s+commentaires)\b", re.I),
        0.9,
    ),
    (
        "audit_opinion",
        re.compile(r"\b(audit(?:or'?s)?\s+(?:report|opinion)|auditeur|révision)\b", re.I),
        0.88,
    ),
    ("covenant_compliance", re.compile(r"\b(covenant|compliance\s+certificate)\b", re.I), 0.85),
    ("news", re.compile(r"\b(reuters|bloomberg|press\s+release|news|article)\b", re.I), 0.7),
]


@dataclass(frozen=True)
class Classification:
    kind: str
    confidence: float
    via: str  # "rule" | "llm" | "fallback"


def classify(
    text: str, *, llm_fallback: Callable[[str], tuple[str, float]] | None = None
) -> Classification:
    """Classify a document from its text.

    ``llm_fallback`` is an optional callable ``(text) -> tuple[str, float]``
    used when the rule layer is unconfident. When unset, low-confidence
    matches fall back to ``kind=other``.
    """
    if not text:
        return Classification("other", 0.0, "fallback")
    sample = text[:4000]
    best_kind = "other"
    best_score = 0.0
    for kind, pattern, score in _RULES:
        if pattern.search(sample):
            if score > best_score:
                best_kind, best_score = kind, score
    if best_score >= CONFIDENCE_THRESHOLD:
        return Classification(best_kind, best_score, "rule")
    if llm_fallback is not None:
        try:
            kind, confidence = llm_fallback(text)
            if confidence >= CONFIDENCE_THRESHOLD:
                return Classification(kind, float(confidence), "llm")
        except Exception:  # noqa: BLE001 - LLM fallback must never crash upload
            pass
    if best_score > 0.0:
        return Classification(best_kind, best_score, "rule")
    return Classification("other", 0.0, "fallback")
