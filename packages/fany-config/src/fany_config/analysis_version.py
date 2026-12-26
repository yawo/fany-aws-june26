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


#: Statement kind -> the blast-radius document type it fingerprints as.
_KIND_TO_DOC_TYPE = {"pl": "profit_and_loss", "bs": "balance_sheet", "cf": "cash_flow"}


def document_type_hashes(nodes: list[dict[str, Any]]) -> dict[str, str]:
    """Per-document-type fingerprint of a graph slice (AGENTS_23 auto-detection).

    Buckets the slice's ``LineItem`` nodes by the document type their statement
    kind maps to and hashes each bucket's ``ulid|value|source_document_ulid``
    rows. Comparing two versions' maps yields ``changed_document_types``
    without the caller having to say what changed. An unmapped statement kind
    fingerprints under its own name, which ``blast_radius`` treats as unknown —
    a conservative full re-run.

    # ponytail: line-item based — a new document with no extracted line items
    # is invisible here; fingerprint SourceDocument nodes too if that bites.
    """
    buckets: dict[str, list[str]] = {}
    for node in nodes:
        if not isinstance(node, dict) or node.get("label") != "LineItem":
            continue
        kind = str(node.get("statement_kind") or "")
        doc_type = _KIND_TO_DOC_TYPE.get(kind, kind or "unknown")
        buckets.setdefault(doc_type, []).append(
            f"{node.get('ulid')}|{node.get('value')}|{node.get('source_document_ulid')}"
        )
    return {
        doc_type: hashlib.sha256("\n".join(sorted(rows)).encode("utf-8")).hexdigest()[:16]
        for doc_type, rows in buckets.items()
    }


class AnalysisVersion(BaseModel):
    """One append-only snapshot of a deal's analysis."""

    deal_id: str
    version: int = Field(..., description="1-based, monotonically increasing per deal.")
    parent_version: int | None = Field(default=None, description="The version this re-ran from.")
    run_id: str
    document_set_hash: str
    created_at: str
    status: str = "completed"
    # AGENTS_24/25: the mode + anonymised dims this run ran under. Recording them
    # here makes the version log the deal's system-of-record for mode (screening
    # vs full — so DCF/LBO can be gated) and for sector/size_band (so the
    # benchmark chip no longer relies on the caller's env-var defaults).
    mode: str = "full"
    sector: str | None = None
    size_band: str | None = None
    # AGENTS_23 auto-detection: per-document-type fingerprint of the slice this
    # version ran on. The next run diffs its own map against this to derive
    # ``changed_document_types`` automatically (P2 #14).
    document_type_hashes: dict[str, str] = Field(default_factory=dict)
    adjusted_financials: dict[str, Any] | None = None
    # DD M8: diligence result snapshot (incl. reviewed finding state) so
    # version diffs can show review decisions; None for legacy runs.
    diligence_result: dict[str, Any] | None = None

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
            "mode": self.mode,
            "sector": self.sector,
            "size_band": self.size_band,
        }


__all__ = ["AnalysisVersion", "document_set_hash", "document_type_hashes"]
