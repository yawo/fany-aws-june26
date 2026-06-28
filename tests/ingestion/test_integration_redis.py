"""Integration: document.ingested event appears on the Redis stream.

Gated by REQUIRES_INFRA=1 because it needs the live Redis container.
"""

from __future__ import annotations

import os
import time

import pytest
import redis
from fany_config import get_settings
from fany_ingestion import extract
from fany_ingestion.events import EventPublisher
from fany_ingestion.registry import DocumentRegistry
from fany_ingestion.storage import InMemoryStorage
from sqlalchemy import create_engine

from tests.ingestion.conftest import make_text_pdf

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_document_ingested_event_on_redis_stream() -> None:
    settings = get_settings()
    r = redis.Redis.from_url(settings.redis_url, decode_responses=True)
    # Ensure the stream exists by reading from a fresh id.
    stream = "fany.events.test"
    r.delete(stream)

    engine = create_engine("sqlite:///:memory:")
    storage = InMemoryStorage()
    publisher = EventPublisher(settings.redis_url, stream=stream)
    registry = DocumentRegistry(
        engine=engine,
        storage=storage,
        encryption_key=settings.document_encryption_key,
        events=publisher,
    )

    content = make_text_pdf("Annual Report 2023 of ACME GmbH")
    registry.ingest(
        filename="annual_report.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        extraction=extract(content, "annual_report.pdf"),
    )

    # Give redis a moment to flush.
    time.sleep(0.2)
    entries = r.xrange(stream)
    assert entries, "no events on stream"
    _, fields = entries[-1]
    assert fields.get("event") == "document.ingested"
    assert "document_ulid" in fields
    r.delete(stream)
