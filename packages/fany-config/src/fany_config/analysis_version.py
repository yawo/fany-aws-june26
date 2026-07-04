"""Analysis version snapshots (AGENTS_23 — "Living Deal").

No data room is complete on day one. Each pipeline run produces an
``AnalysisVersion`` (n, parent, document_set_hash, created_at) with the
adjusted-financials snapshot stored per version, append-only. Two versions can
then be diffed (:func:`fany_config.diff_analyses`) into the one-page delta memo
the partner reads mid-negotiation.
"""

from __future__ import annotations

import hashlib
from typing import Any

from pydantic import BaseModel, Field


def document_set_hash(document_ids: list[str]) -> str:
    """Stable hash of a deal's document set, so an unchanged data room reuses
    the prior version rather than minting a spurious new one."""
    joined = "\n".join(sorted(set(document_ids)))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


class AnalysisVersion(BaseModel):
    """One append-only snapshot of a deal's analysis."""

    deal_id: str
    version: int = Field(..., description="1-based, monotonically increasing per deal.")
    parent_version: int | None = Field(default=None, description="The version this re-ran from.")
    run_id: str
    document_set_hash: str
    created_at: str
    status: str = "completed"
    adjusted_financials: dict[str, Any] | None = None

    def summary(self) -> dict[str, Any]:
        """Version metadata without the full snapshot payload (list view)."""
        return {
            "deal_id": self.deal_id,
            "version": self.version,
            "parent_version": self.parent_version,
            "run_id": self.run_id,
            "document_set_hash": self.document_set_hash,
            "created_at": self.created_at,
            "status": self.status,
        }


__all__ = ["AnalysisVersion", "document_set_hash"]
