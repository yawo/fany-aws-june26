"""Shared fixtures for audit-service tests (AGENTS_08).

Hermetic: in-memory append-only store + capturing feedback stream + mock
anonymiser (PRESIDIO_ENABLED=false). No live postgres or redis.
"""

from __future__ import annotations

from typing import Any

import pytest
from fany_audit import (
    AuditExporter,
    FeedbackPipeline,
    InMemoryAuditStore,
    ProvenanceWalker,
    build_service,
)
from fany_audit.bus import CapturingFeedbackStream
from fastapi.testclient import TestClient


@pytest.fixture
def store() -> InMemoryAuditStore:
    return InMemoryAuditStore()


@pytest.fixture
def feedback_stream() -> CapturingFeedbackStream:
    return CapturingFeedbackStream()


@pytest.fixture
def feedback_pipeline(
    store: InMemoryAuditStore, feedback_stream: CapturingFeedbackStream
) -> FeedbackPipeline:
    return FeedbackPipeline(store, feedback_stream=feedback_stream)


@pytest.fixture
def walker(store: InMemoryAuditStore) -> ProvenanceWalker:
    return ProvenanceWalker(store)


@pytest.fixture
def exporter(store: InMemoryAuditStore) -> AuditExporter:
    return AuditExporter(store, signing_key="test-key")


@pytest.fixture
def anonymiser() -> Any:
    return build_service(presidio_enabled=False)


@pytest.fixture
def client(
    store: InMemoryAuditStore,
    feedback_pipeline: FeedbackPipeline,
    walker: ProvenanceWalker,
    exporter: AuditExporter,
    anonymiser: Any,
) -> TestClient:
    from fany_audit import create_app

    app = create_app(
        store=store,
        anonymiser=anonymiser,
        feedback_pipeline=feedback_pipeline,
        walker=walker,
        exporter=exporter,
    )
    return TestClient(app)
