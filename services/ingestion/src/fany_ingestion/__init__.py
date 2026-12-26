"""fany-ingestion: Layer 1 document management service."""

from __future__ import annotations

from fany_ingestion.app import create_app
from fany_ingestion.classifier import Classification, classify
from fany_ingestion.crypto import open_blob, seal
from fany_ingestion.events import EventPublisher, NullEventPublisher
from fany_ingestion.extractor import ExtractionResult, extract
from fany_ingestion.models import (
    DOCUMENT_KINDS,
    DOCUMENT_LIFECYCLE_STATUSES,
    INFORMATION_STATUSES,
    Base,
    Deal,
    Document,
    DocumentChecklist,
)
from fany_ingestion.presidio import AnonymiseResult, anonymise
from fany_ingestion.readiness import assess as assess_readiness
from fany_ingestion.registry import DocumentRegistry, serialize_document
from fany_ingestion.storage import InMemoryStorage, MinIOStorage

__all__ = [
    "AnonymiseResult",
    "Base",
    "Classification",
    "Deal",
    "DOCUMENT_KINDS",
    "DOCUMENT_LIFECYCLE_STATUSES",
    "INFORMATION_STATUSES",
    "Document",
    "DocumentChecklist",
    "DocumentRegistry",
    "EventPublisher",
    "ExtractionResult",
    "InMemoryStorage",
    "MinIOStorage",
    "NullEventPublisher",
    "anonymise",
    "assess_readiness",
    "classify",
    "create_app",
    "extract",
    "open_blob",
    "seal",
    "serialize_document",
]
