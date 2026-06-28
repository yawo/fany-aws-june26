"""Audit trail envelope contract (owned by AGENTS_08, contract published here).

Every state-changing action emits one of these. AGENTS_01 emits a lightweight
provenance record when a document is ingested so AGENTS_03 can cite page-level
provenance without depending on a separate audit service at build time.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from fany_config.ids import ULID


class AuditEnvelope(BaseModel):
    """Canonical audit trail row shared across services."""

    ulid: ULID
    ts: str = Field(..., description="ISO-8601 UTC timestamp.")
    actor: str = Field(..., description="Service or user that produced the action.")
    action: str
    input_ref: str | None = None
    output_ref: str | None = None
    rule_version: str | None = None
    confidence: float | None = None
    source_refs: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)


class PageProvenance(BaseModel):
    """Page-level provenance for an extracted text block or table.

    AGENTS_03 cites these when linking numbers to footnotes.
    """

    document_ulid: ULID
    page: int
    bbox: tuple[float, float, float, float] | None = None
    text: str | None = None
    source_refs: list[str] = Field(default_factory=list)
