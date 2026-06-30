"""Portfolio monitoring models and service stubs (Year 2).

# ponytail: stub for Year 2
Provides the data model and retrieval contract for recurring portfolio
snapshots. The dashboard app mounts a GET route at
``/dashboard/portfolio/{company_id}`` that returns stored snapshots.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PortfolioSnapshot:
    """A point-in-time metric snapshot for a portfolio company."""

    company_id: str
    deal_id: str
    metrics: dict[str, object] = field(default_factory=dict)
    captured_at: str = ""


def get_snapshots(company_id: str) -> list[PortfolioSnapshot]:
    """Retrieve stored snapshots for a portfolio company.

    # ponytail: stub for Year 2
    Returns an empty list until the snapshot writer lands.
    """
    return []
