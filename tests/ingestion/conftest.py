"""Shared fixtures for ingestion tests.

Most tests run hermetically: SQLite in-memory engine, in-memory storage,
null event publisher. Redis-dependent tests are gated by REQUIRES_INFRA.
"""

from __future__ import annotations

import io
from collections.abc import Iterator

import pytest
from fany_ingestion.events import NullEventPublisher
from fany_ingestion.models import Base
from fany_ingestion.registry import DocumentRegistry
from fany_ingestion.storage import InMemoryStorage
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool


def make_text_pdf(text: str = "Annual Report 2023 of ACME GmbH", *, pages: int = 1) -> bytes:
    """Build a minimal valid PDF whose first page contains ``text``.

    Uses reportlab (pure-python) so tests stay dependency-light and produce
    extractable text reliably across pypdf/docling.
    """
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for _ in range(pages):
        c.drawString(72, 720, text)
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture
def pdf_with_text() -> bytes:
    return make_text_pdf("Annual Report 2023 of ACME GmbH")


@pytest.fixture
def pdf_interim() -> bytes:
    return make_text_pdf("Interim half-year report H1 2023")


@pytest.fixture
def pdf_pii() -> bytes:
    return make_text_pdf("Contact ceo@acme.example IBAN DE89370400440532013000")


@pytest.fixture
def engine() -> Iterator[Engine]:
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


@pytest.fixture
def events() -> NullEventPublisher:
    return NullEventPublisher()


@pytest.fixture
def registry(
    engine: Engine, storage: InMemoryStorage, events: NullEventPublisher
) -> DocumentRegistry:
    return DocumentRegistry(
        engine=engine,
        storage=storage,
        encryption_key="dev-do-not-use-in-prod-32bytes-base64==",
        events=events,
    )
