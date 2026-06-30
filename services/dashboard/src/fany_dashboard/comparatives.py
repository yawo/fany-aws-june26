"""Comparative deal analytics (Year 2).

# ponytail: stub for Year 2
Provides a comparison matrix across multiple deals on selected metrics.
The dashboard app mounts GET ``/dashboard/compare`` that accepts deal_ids
and metrics query params.
"""

from __future__ import annotations


def compare_deals(deal_ids: list[str], metrics: list[str]) -> dict[str, object]:
    """Build a comparison matrix for the given deals and metrics.

    # ponytail: stub for Year 2
    Returns a skeleton structure until the analytics engine lands.
    """
    return {
        "deal_ids": deal_ids,
        "metrics": metrics,
        "matrix": {},
        "status": "not_implemented",
    }
