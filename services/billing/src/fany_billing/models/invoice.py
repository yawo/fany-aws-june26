"""Invoice + refund models (AGENTS_16 §2.4 + §2.5)."""

from __future__ import annotations

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

InvoiceStatus = str  # closed vocabulary comes from Stripe ('paid','open','void',...)


class InvoiceRow(BaseModel):
    """One row from ``billing_history`` (AGENTS_16 §2.4)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    billing_account_id: ULID
    stripe_invoice_id: str
    amount_cents: int = Field(ge=0)
    currency: str = "EUR"
    status: InvoiceStatus
    invoice_pdf_url: str | None = None
    invoice_date: str
    created_at: str


class BillingHistoryResponse(BaseModel):
    invoices: list[InvoiceRow]


class RefundRequest(BaseModel):
    """Admin refund payload (AGENTS_16 §2.5)."""

    model_config = ConfigDict(extra="forbid")

    billing_account_id: ULID
    invoice_id: ULID
    amount_cents: int = Field(ge=0)
    reason: str = Field(min_length=1)


class RefundResponse(BaseModel):
    refund_id: str
    status: str


__all__ = [
    "BillingHistoryResponse",
    "InvoiceRow",
    "InvoiceStatus",
    "RefundRequest",
    "RefundResponse",
]
