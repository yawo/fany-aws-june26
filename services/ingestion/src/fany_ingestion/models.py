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
    status: Mapped[str] = mapped_column(String(32), default="received", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    classification_confidence: Mapped[float | None] = mapped_column(nullable=True)

    deal: Mapped[Deal | None] = relationship(back_populates="documents")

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
