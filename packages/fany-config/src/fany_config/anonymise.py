"""Presidio anonymisation request/response contract (owned by AGENTS_08).

AGENTS_08 owns the Presidio service. This is the published request/response
shape so AGENTS_01 (on upload) and AGENTS_03 (before external LLM calls where
policy requires it) call the same ``POST /anonymise`` contract regardless of
whether the backend is the real Presidio HTTP service or the in-process mock
fixture (``fany_config.presidio_fixture``).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from fany_config.presidio_fixture import DEFAULT_ENTITIES


class AnonymiseRequest(BaseModel):
    """Request body for ``POST /anonymise`` (AGENTS_08)."""

    text: str = Field(..., description="Plain text or Docling JSON serialised to a string.")
    entities: list[str] | None = Field(
        default=None,
        description=(
            "PII entity types to redact. Defaults to the strict EU roster "
            f"{list(DEFAULT_ENTITIES)} (GDPR default-strict posture)."
        ),
    )
    locale: str | None = Field(
        default=None,
        description="Optional EU locale tag (e.g. 'fr-FR') for locale-aware anonymisers.",
    )
    return_mapping: bool = Field(
        default=False,
        description="When true, return a re-identification mapping (authorised roles only).",
    )


class AnonymiseFinding(BaseModel):
    """One redacted PII occurrence."""

    entity_type: str
    start: int
    end: int
    text: str = Field(..., description="The original PII span (kept only in the mapping).")
    replacement: str = Field(..., description="The token substituted into the anonymised text.")


class AnonymiseResponse(BaseModel):
    """Response for ``POST /anonymise``."""

    anonymised: str
    findings: list[AnonymiseFinding] = Field(default_factory=list)
    mapping: dict[str, str] | None = Field(
        default=None,
        description=(
            "replacement -> original token, only present when "
            "return_mapping=True (for authorised-role re-identification)."
        ),
    )
    skipped: bool = Field(
        default=False,
        description="True when the real Presidio backend was bypassed (mock fixture used).",
    )
    locale: str | None = None
    entities: list[str] = Field(default_factory=list)


__all__ = [
    "AnonymiseFinding",
    "AnonymiseRequest",
    "AnonymiseResponse",
]
