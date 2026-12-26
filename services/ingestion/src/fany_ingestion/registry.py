"""Document registry + business logic.

Wraps the SQLAlchemy models with the ingestion workflows: idempotent upload,
checklist management, and coverage computation. Storage-agnostic: it talks to
any object that satisfies the ``fany_config.Storage`` protocol.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Protocol

from fany_config import Storage, new_id
from fany_config.audit_event import AuditEvent, AuditEventType
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from fany_ingestion import crypto
from fany_ingestion.classifier import CONFIDENCE_THRESHOLD, Classification, classify
from fany_ingestion.events import EventPublisher, NullEventPublisher
from fany_ingestion.extractor import ExtractionResult
from fany_ingestion.models import (
    CHECKLIST_STATUSES,
    DOCUMENT_KINDS,
    DOCUMENT_LIFECYCLE_STATUSES,
    INFORMATION_STATUSES,
    INVENTORY_METADATA_FIELDS,
    Base,
    Deal,
    Document,
    DocumentChecklist,
)

log = logging.getLogger("fany_ingestion.registry")

#: Allowed lifecycle transitions (DD M6). ``uploaded -> extracted`` covers the
#: synchronous ingest/attach path; ``uploaded -> reconciled`` is deliberately
#: absent — uploaded is not reconciled, reconciliation is an audited
#: assertion made from ``extracted``/``review_required``.
LIFECYCLE_TRANSITIONS: dict[str, frozenset[str]] = {
    "uploaded": frozenset({"classified", "extracted", "review_required", "failed"}),
    "classified": frozenset({"extracted", "review_required", "failed"}),
    "extracted": frozenset({"review_required", "reconciled"}),
    "review_required": frozenset({"classified", "extracted", "reconciled", "failed"}),
    "reconciled": frozenset({"review_required"}),
    "failed": frozenset({"uploaded"}),
}

#: Metadata fields a reviewer may edit (``classification_via`` is written by
#: the classifier path only). ``status``/``reason`` are handled separately.
EDITABLE_METADATA_FIELDS: tuple[str, ...] = tuple(
    field for field in INVENTORY_METADATA_FIELDS if field != "classification_via"
)

_CURRENCY_RE = re.compile(r"^[A-Za-z]{3}$")
_LANGUAGE_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]+)?$")


def serialize_document(doc: Document) -> dict[str, Any]:
    """Additive document serialization shared by list/get/coverage (DD M6).

    ``status`` is the normalised lifecycle state (legacy ``received`` reads
    as ``uploaded``); classifier ``kind`` stays immutable alongside
    ``effective_kind``. Unknown metadata serialises as ``None``.
    """
    return {
        "ulid": doc.ulid,
        "deal_id": doc.deal_id,
        "filename": doc.filename,
        "mime": doc.mime,
        "kind": doc.kind,
        "effective_kind": doc.effective_kind,
        "corrected_kind": doc.corrected_kind,
        "status": doc.lifecycle_status,
        "lifecycle_status": doc.lifecycle_status,
        "classification_confidence": doc.classification_confidence,
        "classification_via": doc.classification_via,
        "entity_name": doc.entity_name,
        "perimeter": doc.perimeter,
        "reporting_period": doc.reporting_period,
        "currency": doc.currency,
        "units": doc.units,
        "language": doc.language,
        "information_status": doc.information_status,
        "version_label": doc.version_label,
        "superseded_by_ulid": doc.superseded_by_ulid,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "extracted_at": doc.extracted_at.isoformat() if doc.extracted_at else None,
    }


def _extraction_status(
    effective_kind: str, confidence: float | None, *, corrected: bool = False
) -> str:
    """Lifecycle state after extraction lands (DD M6 acceptance).

    Unknown/low-confidence classification stays ``review_required`` — an
    extraction payload alone never promotes a document to ``extracted``. A
    reviewer correction resolves the classification, so it counts as known.
    """
    if effective_kind != "other" and (corrected or (confidence or 0.0) >= CONFIDENCE_THRESHOLD):
        return "extracted"
    return "review_required"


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
        if row.status == "not_applicable":
            # DD M6: an explicit not-applicable decision is not undone by a
            # document arriving; readiness excludes the group either way.
            return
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
                # DD M6 lifecycle: no extraction yet -> uploaded (never the
                # legacy "received"); with extraction, unknown/low-confidence
                # classification stays review_required.
                status=(
                    _extraction_status(kind, confidence) if extraction is not None else "uploaded"
                ),
                extracted_at=datetime.now(UTC) if extraction is not None else None,
                classification_confidence=confidence,
                classification_via=classification.via if classification else None,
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
        writes the encrypted blob + an ``uploaded`` document row, returns 201,
        then the arq ``extract_document`` task calls this to store the Docling
        result + transition the document to ``extracted`` (or
        ``review_required`` when classification is unknown/low-confidence,
        DD M6). Idempotent: a second attach on an already-extracted or
        reconciled document does not demote its lifecycle state.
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
            # A classifier kind already recorded is immutable (DD M6): only a
            # still-unclassified "other" row takes the fresh classification.
            classification = classify("\n".join(b.text for b in extraction.text_blocks[:20]))
            if existing.kind == "other":
                existing.kind = classification.kind
                existing.classification_confidence = classification.confidence
                existing.classification_via = classification.via
                if existing.deal_id:
                    self._auto_mark_received(
                        session, existing.deal_id, existing.effective_kind, document_ulid
                    )
            previous_status = existing.lifecycle_status
            if previous_status not in ("extracted", "reconciled"):
                existing.status = _extraction_status(
                    existing.effective_kind,
                    existing.classification_confidence,
                    corrected=bool(existing.corrected_kind),
                )
            existing.extracted_at = datetime.now(UTC)
            deal_id = existing.deal_id
            new_status = existing.lifecycle_status
            session.commit()
            session.refresh(existing)
        if new_status != previous_status:
            self._emit_audit(
                AuditEventType.DOCUMENT_LIFECYCLE_CHANGED,
                actor="ingestion-extractor",
                document_ulid=document_ulid,
                deal_id=deal_id,
                extra={"status_from": previous_status, "status_to": new_status},
            )
        return existing

    # ------------------------------------------------- lifecycle + metadata
    def _emit_audit(
        self,
        event_type: AuditEventType,
        *,
        actor: str,
        document_ulid: str,
        deal_id: str | None,
        extra: dict[str, Any],
    ) -> None:
        """Best-effort audit publish after commit (DD M6).

        Carries actor + field/status from-to only — never document content.
        A publisher failure must not undo or fail the committed change.
        """
        event = AuditEvent(
            ts=datetime.now(UTC).isoformat(),
            event=event_type,
            actor=actor,
            deal_id=deal_id,
            input_ref=document_ulid,
            output_ref=document_ulid,
            extra=extra,
        )
        try:
            self.events.publish_audit(event)
        except Exception as exc:  # best-effort by design
            log.warning("audit emit failed for %s: %s", event_type, exc)

    def transition(
        self,
        document_ulid: str,
        new_status: str,
        *,
        actor: str,
        reason: str | None = None,
    ) -> Document:
        """Move a document through its lifecycle, audited (DD M6).

        ``actor`` is required; the allowed map is :data:`LIFECYCLE_TRANSITIONS`
        (legacy ``received`` rows transition from ``uploaded``). A same-status
        call is an idempotent no-op. Manual ``reconciled`` is an audited
        assertion by the actor, reachable only from extracted/review states.
        """
        if not actor or not actor.strip():
            raise ValueError("actor is required for lifecycle transitions")
        if new_status not in DOCUMENT_LIFECYCLE_STATUSES:
            raise ValueError(f"unknown lifecycle status {new_status!r}")
        with self._sessionmaker() as session:
            doc = session.scalar(select(Document).where(Document.ulid == document_ulid))
            if doc is None:
                raise KeyError(document_ulid)
            current = doc.lifecycle_status
            if current == new_status:
                return doc
            if new_status not in LIFECYCLE_TRANSITIONS.get(current, frozenset()):
                raise ValueError(f"lifecycle transition {current} -> {new_status} is not allowed")
            doc.status = new_status
            deal_id = doc.deal_id
            session.commit()
            session.refresh(doc)
        extra: dict[str, Any] = {"status_from": current, "status_to": new_status}
        if reason:
            extra["reason"] = reason[:200]
        self._emit_audit(
            AuditEventType.DOCUMENT_LIFECYCLE_CHANGED,
            actor=actor.strip(),
            document_ulid=document_ulid,
            deal_id=deal_id,
            extra=extra,
        )
        return doc

    def _validate_metadata_value(self, field: str, value: Any) -> str | None:
        """Normalise one metadata value; ``None``/blank clears to unknown."""
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(f"{field} must be a string or null")
        cleaned = value.strip()
        if not cleaned:
            return None
        max_len = INVENTORY_METADATA_FIELDS[field]
        if len(cleaned) > max_len:
            raise ValueError(f"{field} exceeds {max_len} characters")
        if field == "currency":
            if not _CURRENCY_RE.match(cleaned):
                raise ValueError("currency must be a 3-letter ISO code")
            return cleaned.upper()
        if field == "language":
            if not _LANGUAGE_RE.match(cleaned):
                raise ValueError("language must be a language tag like 'en' or 'fr-FR'")
            return cleaned.lower()
        if field == "information_status" and cleaned not in INFORMATION_STATUSES:
            raise ValueError(f"information_status must be one of {list(INFORMATION_STATUSES)}")
        if field == "corrected_kind" and cleaned not in DOCUMENT_KINDS:
            raise ValueError(f"corrected_kind must be one of {list(DOCUMENT_KINDS)}")
        return cleaned

    def patch_metadata(
        self,
        document_ulid: str,
        updates: dict[str, Any],
        *,
        actor: str,
    ) -> Document:
        """Apply reviewer metadata edits (+ optional lifecycle status), audited.

        Allow-listed fields only (see :data:`EDITABLE_METADATA_FIELDS`, plus
        ``status`` and ``reason``); the classifier ``kind``/confidence and
        ``classification_via`` are immutable here. A ``corrected_kind`` change
        re-marks the checklist for the new effective kind and demotes the old
        kind's row to ``missing`` only when that row pointed at this document
        and no other document still carries the old effective kind.
        """
        if not actor or not actor.strip():
            raise ValueError("actor is required for metadata edits")
        unknown_fields = set(updates) - set(EDITABLE_METADATA_FIELDS) - {"status", "reason"}
        if unknown_fields:
            raise ValueError(f"unknown metadata fields: {sorted(unknown_fields)}")
        if not updates:
            raise ValueError("no metadata fields provided")
        reason = updates.get("reason")
        if reason is not None and not isinstance(reason, str):
            raise ValueError("reason must be a string")

        cleaned: dict[str, str | None] = {
            field: self._validate_metadata_value(field, updates[field])
            for field in EDITABLE_METADATA_FIELDS
            if field in updates
        }
        new_status = updates.get("status")
        if new_status is not None and new_status not in DOCUMENT_LIFECYCLE_STATUSES:
            raise ValueError(f"unknown lifecycle status {new_status!r}")

        with self._sessionmaker() as session:
            doc = session.scalar(select(Document).where(Document.ulid == document_ulid))
            if doc is None:
                raise KeyError(document_ulid)

            superseded_by = cleaned.get("superseded_by_ulid")
            if "superseded_by_ulid" in cleaned and superseded_by is not None:
                if superseded_by == document_ulid:
                    raise ValueError("a document cannot supersede itself")
                target = session.scalar(select(Document).where(Document.ulid == superseded_by))
                if target is None:
                    raise ValueError(f"superseded_by_ulid {superseded_by!r} not found")
                if target.deal_id != doc.deal_id:
                    raise ValueError("superseded_by_ulid belongs to another deal")
                # Reject cycles: walking the supersession chain must not
                # come back to this document.
                seen: set[str] = set()
                cursor: Document | None = target
                while cursor is not None and cursor.superseded_by_ulid:
                    nxt = cursor.superseded_by_ulid
                    if nxt == document_ulid or nxt in seen:
                        raise ValueError("supersession cycle")
                    seen.add(nxt)
                    cursor = session.scalar(select(Document).where(Document.ulid == nxt))

            current_status = doc.lifecycle_status
            if (
                new_status is not None
                and new_status != current_status
                and new_status not in LIFECYCLE_TRANSITIONS.get(current_status, frozenset())
            ):
                raise ValueError(
                    f"lifecycle transition {current_status} -> {new_status} is not allowed"
                )

            changes: dict[str, dict[str, Any]] = {}
            old_effective = doc.effective_kind
            for field, value in cleaned.items():
                previous = getattr(doc, field)
                if previous != value:
                    changes[field] = {"from": previous, "to": value}
                    setattr(doc, field, value)

            if "corrected_kind" in changes and doc.deal_id:
                new_effective = doc.effective_kind
                if new_effective != old_effective:
                    old_row = session.scalar(
                        select(DocumentChecklist).where(
                            DocumentChecklist.deal_id == doc.deal_id,
                            DocumentChecklist.kind == old_effective,
                        )
                    )
                    if old_row is not None and old_row.document_ulid == document_ulid:
                        others = [
                            d
                            for d in session.scalars(
                                select(Document).where(Document.deal_id == doc.deal_id)
                            )
                            if d.ulid != document_ulid and d.effective_kind == old_effective
                        ]
                        if not others:
                            old_row.status = "missing"
                            old_row.document_ulid = None
                    self._auto_mark_received(session, doc.deal_id, new_effective, document_ulid)

            status_changed = new_status is not None and new_status != current_status
            if status_changed:
                doc.status = new_status  # type: ignore[assignment]
            deal_id = doc.deal_id
            session.commit()
            session.refresh(doc)

        if changes:
            self._emit_audit(
                AuditEventType.DOCUMENT_METADATA_UPDATED,
                actor=actor.strip(),
                document_ulid=document_ulid,
                deal_id=deal_id,
                extra={"fields": changes},
            )
        if status_changed:
            extra: dict[str, Any] = {"status_from": current_status, "status_to": new_status}
            if reason:
                extra["reason"] = reason[:200]
            self._emit_audit(
                AuditEventType.DOCUMENT_LIFECYCLE_CHANGED,
                actor=actor.strip(),
                document_ulid=document_ulid,
                deal_id=deal_id,
                extra=extra,
            )
        return doc

    def readiness(
        self,
        deal_id: str,
        *,
        template: str = "financial_dd",
        periods: Sequence[str] = (),
    ) -> dict[str, Any]:
        """Data-room readiness report for a deal (DD M6, see readiness.py)."""
        from fany_ingestion.readiness import assess

        with self._sessionmaker() as session:
            docs = list(session.scalars(select(Document).where(Document.deal_id == deal_id)))
            checklist = list(
                session.scalars(
                    select(DocumentChecklist).where(DocumentChecklist.deal_id == deal_id)
                )
            )
        return assess(docs, checklist, template=template, periods=periods, deal_id=deal_id)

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
        # Additive DD M6 fields (effective_kind, lifecycle, inventory
        # metadata); legacy keys keep their meaning, ``status`` normalised.
        analysed = [serialize_document(d) for d in docs]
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
