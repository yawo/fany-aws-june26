"""fany-audit: audit trail, Presidio anonymisation, and feedback pipeline (AGENTS_08).

Owns the append-only, versioned JSON audit trail consumed from the platform
event bus (AGENTS_01/03/04/05/06/07 publish to ``fany:audit``), the Presidio
anonymisation service (``POST /anonymise``), and the practitioner feedback
loop that writes ``feedback.received`` back to AGENTS_04 via the Redis stream.

Public surface:
    AuditStore / InMemoryAuditStore / PostgresAuditStore — append-only store.
    DuplicateAuditEventError — append-only enforcement.
    AuditBusConsumer — Redis stream -> store bridge.
    FeedbackPipeline — /feedback endpoint + feedback.received publisher.
    AnonymiseService — Presidio anonymisation (mock + real).
    ProvenanceWalker — /audit/trace/{entity_ulid} chain builder.
    AuditExporter — signed, versioned /audit/export.
    create_app — FastAPI app.

Contracts published in ``fany_config``:
    AuditEvent / AuditEventType / AUDIT_SCHEMA_VERSION
    FeedbackRequest / FeedbackRecord / FeedbackDecision
    AnonymiseRequest / AnonymiseResponse / AnonymiseFinding
    ProvenanceTrace / ProvenanceNode
"""

from __future__ import annotations

from fany_audit.anonymise import AnonymiseService, build_service
from fany_audit.api import create_app
from fany_audit.bus import (
    AUDIT_STREAM,
    FEEDBACK_STREAM,
    AuditBusConsumer,
    CapturingFeedbackStream,
    FeedbackStream,
    NullAuditBusConsumer,
    NullFeedbackStream,
    RedisFeedbackStream,
    build_feedback_stream,
)
from fany_audit.export import AuditExporter
from fany_audit.feedback import FeedbackPipeline
from fany_audit.store import (
    AuditStore,
    DuplicateAuditEventError,
    InMemoryAuditStore,
    PostgresAuditStore,
    build_store,
)
from fany_audit.trace import GraphClient, NullGraphClient, ProvenanceWalker

__all__ = [
    "AUDIT_STREAM",
    "AnonymiseService",
    "AuditBusConsumer",
    "NullAuditBusConsumer",
    "AuditExporter",
    "AuditStore",
    "CapturingFeedbackStream",
    "DuplicateAuditEventError",
    "FEEDBACK_STREAM",
    "FeedbackPipeline",
    "FeedbackStream",
    "GraphClient",
    "InMemoryAuditStore",
    "NullFeedbackStream",
    "NullGraphClient",
    "PostgresAuditStore",
    "ProvenanceWalker",
    "RedisFeedbackStream",
    "build_feedback_stream",
    "build_service",
    "build_store",
    "create_app",
]
