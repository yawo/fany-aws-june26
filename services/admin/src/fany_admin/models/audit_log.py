"""Pydantic models for the admin ``audit_logs`` table (AGENTS_14 §2.3).

Distinct from the AGENTS_08 append-only ``audit_events`` trail: this records
*admin* actions specifically (who invited whom, who adjusted credits, ...).
Every admin action is *also* emitted as an AGENTS_08 ``AuditEvent`` so the two
trails stay consistent (AGENTS_14 §4 "Every admin action emits an audit event").
"""

from __future__ import annotations

from typing import Any

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field


class AuditLog(BaseModel):
    """One row from ``audit_logs``."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    user_id: ULID | None = None
    user_email: str | None = None
    action: str
    resource_type: str
    resource_id: ULID | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    ip_address: str | None = None
    created_at: str


class AuditLogListResponse(BaseModel):
    logs: list[AuditLog]
    total: int


__all__ = ["AuditLog", "AuditLogListResponse"]
