"""Append-only audit trail store (AGENTS_08)."""

from fany_audit.store.base import (
    AuditStore,
    DuplicateAuditEventError,
    InMemoryAuditStore,
    PostgresAuditStore,
    build_store,
)

__all__ = [
    "AuditStore",
    "DuplicateAuditEventError",
    "InMemoryAuditStore",
    "PostgresAuditStore",
    "build_store",
]
