"""Document registry + business logic.

Wraps the SQLAlchemy models with the ingestion workflows: idempotent upload,
checklist management, and coverage computation. Storage-agnostic: it talks to
any object that satisfies the ``fany_config.Storage`` protocol.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, Protocol

from fany_config import Storage, new_id
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from fany_ingestion import crypto
from fany_ingestion.classifier import Classification, classify
from fany_ingestion.events import EventPublisher, NullEventPublisher
from fany_ingestion.extractor import ExtractionResult
from fany_ingestion.models import (
    CHECKLIST_STATUSES,
    DOCUMENT_KINDS,
    Base,
    Deal,
    Document,
    DocumentChecklist,
)


class _ExtractorFn(Protocol):
    def __call__(
        self,
        content: bytes,
        filename: str,
        *,
        classify_text: bool = ...,
        llm_fallback: object | None = ...,
    ) -> ExtractionResult: ...


class DocumentRegistry:
    """Owns the document/checklist/deal workflows and the encrypted storage."""

    def __init__(
        self,
        engine: Engine,
        storage: Storage,
        encryption_key: str,
        events: EventPublisher | NullEventPublisher | None = None,
        bucket: str = "fany-documents",
    ) -> None:
        self.engine = engine
        self.storage = storage
        self.encryption_key = encryption_key
        self.encryption_key_id = crypto.key_id_for(encryption_key)
        self.events = events or NullEventPublisher()
        self.bucket = bucket
        self._sessionmaker = sessionmaker(bind=engine, expire_on_commit=False)
        Base.metadata.create_all(engine)

    # ------------------------------------------------------------------ deals
    def create_deal(self, client_id: str) -> Deal:
        with self._sessionmaker() as session:
            deal = Deal(ulid=new_id(), client_id=client_id, status="pending")
            session.add(deal)
            session.commit()
            session.refresh(deal)
            return deal

    def ensure_deal(self, deal_id: str, client_id: str) -> Deal:
        """The deal row for a client-chosen ``deal_id``, created on first upload.

        Documents reference ``deals.ulid``; without this a first upload to a
        new deal violated the foreign key on Postgres (SQLite never enforced
        it). A deal owned by another client is refused.
        """
        with self._sessionmaker() as session:
            deal = session.scalar(select(Deal).where(Deal.ulid == deal_id))
            if deal is None:
                deal = Deal(ulid=deal_id, client_id=client_id, status="pending")
                session.add(deal)
                session.commit()
                session.refresh(deal)
            elif deal.client_id != client_id:
                raise PermissionError(f"deal {deal_id} belongs to another client")
            return deal

    def get_deal(self, deal_id: str) -> Deal | None:
        with self._sessionmaker() as session:
            return session.scalar(select(Deal).where(Deal.ulid == deal_id))

    # ------------------------------------------------------------- checklist
    def set_checklist(self, deal_id: str, types: list[str]) -> list[DocumentChecklist]:
        """Create/replace the expected document types for a deal.

        Each provided type becomes a ``missing`` row (unless a doc already
        matched it). Existing rows for types not in ``types`` are left intact.
        """
        normalised = [t for t in types if t in DOCUMENT_KINDS]
        with self._sessionmaker() as session:
            existing = {
                row.kind: row
                for row in session.scalars(
                    select(DocumentChecklist).where(DocumentChecklist.deal_id == deal_id)
                )
            }
            for kind in normalised:
                if kind not in existing:
                    session.add(DocumentChecklist(deal_id=deal_id, kind=kind, status="missing"))
            session.commit()
            return list(
                session.scalars(
                    select(DocumentChecklist).where(DocumentChecklist.deal_id == deal_id)
                )
            )

    def patch_checklist(
        self, deal_id: str, kind: str, status: str, document_ulid: str | None = None
    ) -> DocumentChecklist | None:
        if status not in CHECKLIST_STATUSES:
            raise ValueError(f"unknown checklist status {status!r}")
        with self._sessionmaker() as session:
            row = session.scalar(
                select(DocumentChecklist).where(
                    DocumentChecklist.deal_id == deal_id, DocumentChecklist.kind == kind
                )
            )
            if row is None:
                row = DocumentChecklist(deal_id=deal_id, kind=kind, status=status)
                session.add(row)
            row.status = status
            if document_ulid:
                row.document_ulid = document_ulid
            session.commit()
            session.refresh(row)
            return row

    def _auto_mark_received(
        self, session: Session, deal_id: str, kind: str, document_ulid: str
    ) -> None:
        row = session.scalar(
            select(DocumentChecklist).where(
                DocumentChecklist.deal_id == deal_id, DocumentChecklist.kind == kind
            )
        )
        if row is None:
            # No checklist yet: still record an ad-hoc received row so coverage
            # can surface analysed documents even without a declared checklist.
            row = DocumentChecklist(deal_id=deal_id, kind=kind, status="received")
            session.add(row)
        row.status = "received"
        row.document_ulid = document_ulid

    # ------------------------------------------------------------- documents
    def ingest(
        self,
        *,
        filename: str,
        content: bytes,
        mime: str,
        client_id: str,
        deal_id: str | None = None,
        classification: Classification | None = None,
        extraction: ExtractionResult | None = None,
    ) -> tuple[Document, bool]:
        """Idempotently ingest a document.

        Returns ``(document, created)``. Re-uploading the same ``sha256`` within
        a deal returns the existing row.
        """
        sha = crypto.sha256_hex(content)
        # Ensure a deal exists (v1: auto-create when not provided).
        if deal_id is None:
            deal = self.create_deal(client_id)
            deal_id = deal.ulid
        else:
            self.ensure_deal(deal_id, client_id)
        with self._sessionmaker() as session:
            existing = session.scalar(
                select(Document).where(Document.deal_id == deal_id, Document.sha256 == sha)
            )
            if existing is not None:
                return existing, False

            kind = classification.kind if classification else "other"
            confidence = classification.confidence if classification else 0.0
            storage_key = f"{deal_id}/{new_id()}/{filename}.enc"
            encrypted = crypto.seal(content, self.encryption_key, key_id=self.encryption_key_id)
            self.storage.put(storage_key, encrypted, content_type=mime)

            extraction_key: str | None = None
            if extraction is not None:
                extraction_key = f"{deal_id}/{new_id()}/{filename}.extraction.json.enc"
                payload = json.dumps(extraction.to_dict()).encode("utf-8")
                self.storage.put(
                    extraction_key,
                    crypto.seal(payload, self.encryption_key, key_id=self.encryption_key_id),
                    content_type="application/json",
                )

            doc = Document(
                ulid=new_id(),
                client_id=client_id,
                deal_id=deal_id,
                filename=filename,
                mime=mime,
                kind=kind,
                sha256=sha,
                storage_key=storage_key,
                extraction_key=extraction_key,
                encryption_key_id=self.encryption_key_id,
                status="extracted" if extraction is not None else "received",
                extracted_at=datetime.now(UTC) if extraction is not None else None,
                classification_confidence=confidence,
            )
            session.add(doc)
            self._auto_mark_received(session, deal_id, kind, doc.ulid)
            session.commit()
            session.refresh(doc)
        self.events.publish_document_ingested(doc.ulid, deal_id, kind)
        return doc, True

    def get_document(self, document_ulid: str) -> Document | None:
        with self._sessionmaker() as session:
            return session.scalar(select(Document).where(Document.ulid == document_ulid))

    def decrypted_blob(self, document_ulid: str) -> bytes:
        doc = self.get_document(document_ulid)
        if doc is None:
            raise KeyError(document_ulid)
        sealed = self.storage.get(doc.storage_key)
        return crypto.open_blob(sealed, self.encryption_key)

    def extraction_payload(self, document_ulid: str) -> dict[str, Any]:
        doc = self.get_document(document_ulid)
        if doc is None or doc.extraction_key is None:
            raise KeyError(document_ulid)
        sealed = self.storage.get(doc.extraction_key)
        raw = crypto.open_blob(sealed, self.encryption_key)
        data = json.loads(raw)
        assert isinstance(data, dict)
        return data

    def attach_extraction(self, document_ulid: str, extraction: ExtractionResult) -> Document:
        """Attach an extraction result to an existing document (FULL_REVIEW_1 B2).

        The async extraction path (``POST /documents`` with ``ASYNC_EXTRACTION=1``)
        writes the encrypted blob + a ``received`` document row, returns 201,
        then the arq ``extract_document`` task calls this to store the Docling
        result + transition the document to ``extracted``. Idempotent: a second
        attach on an already-extracted document is a no-op (the extraction blob
        is overwritten, but the status stays ``extracted``).
        """
        doc = self.get_document(document_ulid)
        if doc is None:
            raise KeyError(document_ulid)
        payload = json.dumps(extraction.to_dict()).encode("utf-8")
        extraction_key = (
            doc.extraction_key or f"{doc.deal_id}/{new_id()}/{doc.filename}.extraction.json.enc"
        )
        self.storage.put(
            extraction_key,
            crypto.seal(payload, self.encryption_key, key_id=self.encryption_key_id),
            content_type="application/json",
        )
        with self._sessionmaker() as session:
            existing = session.scalar(select(Document).where(Document.ulid == document_ulid))
            if existing is None:
                raise KeyError(document_ulid)
            existing.extraction_key = extraction_key
            # The async path stores the row before Docling runs; classify now
            # (it was left "other", which the graph reads as a non-statement).
            classification = classify("\n".join(b.text for b in extraction.text_blocks[:20]))
            if existing.kind == "other" and existing.deal_id:
                existing.kind = classification.kind
                existing.classification_confidence = classification.confidence
                self._auto_mark_received(session, existing.deal_id, existing.kind, document_ulid)
            existing.status = "extracted"
            existing.extracted_at = datetime.now(UTC)
            session.commit()
            session.refresh(existing)
            return existing

    def delete_document(self, document_ulid: str) -> None:
        """Delete a document and its storage blobs (GDPR right-to-erasure)."""
        doc = self.get_document(document_ulid)
        if doc is None:
            raise KeyError(document_ulid)
        self.storage.delete(doc.storage_key)
        if doc.extraction_key:
            self.storage.delete(doc.extraction_key)
        with self._sessionmaker() as session:
            existing = session.scalar(select(Document).where(Document.ulid == document_ulid))
            if existing:
                session.delete(existing)
                session.commit()

    def offboard_deal(self, deal_id: str) -> dict[str, Any]:
        """Deal-level offboarding (AGENTS_30): purge raw documents for a deal.

        Deletes every document blob + extraction for the deal (reusing the
        per-document right-to-erasure path). The audit trail (owned by the audit
        service) and the anonymised benchmark aggregates (owned by the rules
        service) are **not** touched here — the carve-out that protects the moat
        is that this flow only ever deletes documents. Returns a manifest a DPA
        negotiation can point at.
        """
        with self._sessionmaker() as session:
            ulids = list(session.scalars(select(Document.ulid).where(Document.deal_id == deal_id)))
        for ulid in ulids:
            self.delete_document(ulid)
        return {
            "deal_id": deal_id,
            "documents_purged": len(ulids),
            "audit_trail_retained": True,
            "benchmark_observations_retained": True,
        }

    def signed_url(self, document_ulid: str, expires_seconds: int = 900) -> str:
        doc = self.get_document(document_ulid)
        if doc is None:
            raise KeyError(document_ulid)
        url: Any = self.storage.presigned_get(doc.storage_key, expires_seconds=expires_seconds)
        return str(url)

    # --------------------------------------------------------------- coverage
    def coverage(self, deal_id: str) -> dict[str, Any]:
        """Return the data-room coverage map for a deal.

        Groups documents + checklist rows into analysed / missing / requested /
        not_applicable buckets, the shape AGENTS_09 consumes.
        """
        with self._sessionmaker() as session:
            docs = list(session.scalars(select(Document).where(Document.deal_id == deal_id)))
            checklist = list(
                session.scalars(
                    select(DocumentChecklist).where(DocumentChecklist.deal_id == deal_id)
                )
            )
        analysed = [
            {"ulid": d.ulid, "kind": d.kind, "filename": d.filename, "status": d.status}
            for d in docs
        ]
        by_kind = {c.kind: c for c in checklist}
        missing = [{"kind": c.kind} for c in checklist if c.status == "missing"]
        requested = [{"kind": c.kind} for c in checklist if c.status == "requested"]
        not_applicable = [{"kind": c.kind} for c in checklist if c.status == "not_applicable"]
        return {
            "deal_id": deal_id,
            "analysed": analysed,
            "missing": missing,
            "requested": requested,
            "not_applicable": not_applicable,
            "counts": {
                "analysed": len(analysed),
                "missing": len(missing),
                "requested": len(requested),
                "not_applicable": len(not_applicable),
                "checklist_types": len(by_kind),
            },
        }
