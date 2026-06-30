"""IFRS normalisation service (AGENTS_02)."""

from __future__ import annotations

from fany_graph.ifrs.coverage import CoverageStats, coverage_report, get_coverage_stats
from fany_graph.ifrs.normaliser import (
    DEFAULT_DATA_ROOT,
    FUZZY_MIN_RATIO,
    REVIEW_THRESHOLD,
    IFRSNormaliser,
    NormalisationResult,
)

__all__ = [
    "DEFAULT_DATA_ROOT",
    "FUZZY_MIN_RATIO",
    "IFRSNormaliser",
    "NormalisationResult",
    "REVIEW_THRESHOLD",
    "CoverageStats",
    "coverage_report",
    "get_coverage_stats",
]
