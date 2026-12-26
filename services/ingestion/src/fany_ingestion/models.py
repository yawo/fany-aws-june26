"""SQLAlchemy models for the ingestion registry.

Tables:
    deals                  — one row per engagement (billing-ready, v1 minimal).
    documents              — the document registry (one row per uploaded file).
    documents_checklist    — expected document types per deal + their status.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _utcnow() -> datetime:
    return datetime.now(UTC)


#: Canonical document kinds (AGENTS_01 scope + checklist superset).
DOCUMENT_KINDS: tuple[str, ...] = (
    "annual_report",
    "interim",
    "management_letter",
    "audit_opinion",
    "covenant_compliance",
    "news",
    "other",
)

#: Checklist statuses.
CHECKLIST_STATUSES: tuple[str, ...] = ("missing", "requested", "received", "not_applicable")

#: Document lifecycle states (DD M6), stored in ``documents.status``. Distinct
#: from the checklist statuses above: checklist ``received`` only means the
#: expected file arrived; it says nothing about extraction or reconciliation.
#: The legacy value ``"received"`` may still sit in old rows; it is read as
#: ``"uploaded"`` (see :attr:`Document.lifecycle_status`) and never written.
DOCUMENT_LIFECYCLE_STATUSES: tuple[str, ...] = (
    "uploaded",
    "classified",
    "extracted",
    "review_required",
    "reconciled",
    "failed",
)

#: Inventory information-status vocabulary (DD M6). Plain strings validated in
#: the registry, not a Postgres enum, so the vocabulary can grow additively.
INFORMATION_STATUSES: tuple[str, ...] = ("draft", "final", "audited", "management")

#: Nullable inventory metadata columns (DD M6) with their max lengths. Unknown
#: metadata stays ``NULL`` — it is never guessed. ``classification_via`` is
#: written by the classifier path only, not by metadata edits.
INVENTORY_METADATA_FIELDS: dict[str, int] = {
    "entity_name": 256,
    "perimeter": 128,
    "reporting_period": 32,
    "currency": 3,
    "units": 32,
    "language": 16,
    "information_status": 32,
    "version_label": 64,
    "superseded_by_ulid": 26,
    "corrected_kind": 32,
    "classification_via": 16,
}

#: Deal lifecycle statuses.
DEAL_STATUSES: tuple[str, ...] = ("pending", "in_progress", "completed")


class Deal(Base):
    __tablename__ = "deals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ulid: Mapped[str] = mapped_column(String(26), unique=True, index=True, nullable=False)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        SAEnum(*DEAL_STATUSES, name="deal_status"), default="pending", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    documents: Mapped[list[Document]] = relationship(back_populates="deal")
    checklist: Mapped[list[DocumentChecklist]] = relationship(
        back_populates="deal", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("status IN ('pending','in_progress','completed')", name="ck_deals_status"),
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ulid: Mapped[str] = mapped_column(String(26), unique=True, index=True, nullable=False)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    deal_id: Mapped[str | None] = mapped_column(
        String(26), ForeignKey("deals.ulid"), nullable=True, index=True
    )
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    mime: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(
        SAEnum(*DOCUMENT_KINDS, name="document_kind"), default="other", nullable=False
    )
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    extraction_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    encryption_key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Lifecycle state (DOCUMENT_LIFECYCLE_STATUSES); legacy rows may hold
    #: "received", normalised to "uploaded" on read, never written again.
    status: Mapped[str] = mapped_column(String(32), default="uploaded", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    classification_confidence: Mapped[float | None] = mapped_column(nullable=True)
    # --- DD M6 inventory metadata (all nullable; unknown stays unknown) ---
    entity_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    perimeter: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reporting_period: Mapped[str | None] = mapped_column(String(32), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    units: Mapped[str | None] = mapped_column(String(32), nullable=True)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    information_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    version_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    superseded_by_ulid: Mapped[str | None] = mapped_column(
        String(26), ForeignKey("documents.ulid"), nullable=True
    )
    #: Reviewer-corrected kind; the classifier's ``kind``/confidence are
    #: immutable, corrections land here (see ``effective_kind``).
    corrected_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)
    #: How the classifier decided: "rule" | "llm" | "fallback".
    classification_via: Mapped[str | None] = mapped_column(String(16), nullable=True)

    deal: Mapped[Deal | None] = relationship(back_populates="documents")

    @property
    def effective_kind(self) -> str:
        """Reviewer-corrected kind when set, else the classifier kind."""
        return self.corrected_kind or self.kind

    @property
    def lifecycle_status(self) -> str:
        """Lifecycle state with legacy ``"received"`` normalised to uploaded."""
        return "uploaded" if self.status == "received" else self.status

    @property
    def is_superseded(self) -> bool:
        return self.superseded_by_ulid is not None

    __table_args__ = (
        UniqueConstraint("deal_id", "sha256", name="uq_documents_deal_sha256"),
        Index("ix_documents_deal_kind", "deal_id", "kind"),
    )


class DocumentChecklist(Base):
    __tablename__ = "documents_checklist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    deal_id: Mapped[str] = mapped_column(
        String(26), ForeignKey("deals.ulid"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="missing", nullable=False)
    document_ulid: Mapped[str | None] = mapped_column(
        String(26), ForeignKey("documents.ulid"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    deal: Mapped[Deal] = relationship(back_populates="checklist")

    __table_args__ = (
        UniqueConstraint("deal_id", "kind", name="uq_checklist_deal_kind"),
        Index("ix_checklist_deal_status", "deal_id", "status"),
    )
