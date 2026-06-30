"""Invoice history service (AGENTS_16 §2.5).

Records a ``billing_history`` row per Stripe invoice + exposes the list to
``GET /billing/history``. The billing store owns the rows; this service is the
thin orchestration layer (mirrors the AGENTS_14/15 service pattern).
"""

from __future__ import annotations

import logging

from fany_config import new_id

from fany_billing.models import InvoiceRow
from fany_billing.storage import BillingStore

log = logging.getLogger("fany_billing.invoice")


class InvoiceService:
    """Invoice history + refund orchestration (AGENTS_16 §2.5 + §2.6)."""

    def __init__(self, store: BillingStore) -> None:
        self._store = store

    def record_invoice(
        self,
        *,
        billing_account_id: str,
        stripe_invoice_id: str,
        amount_cents: int,
        currency: str,
        status: str,
        invoice_pdf_url: str | None,
        invoice_date: str,
    ) -> InvoiceRow:
        from datetime import UTC, datetime

        row = InvoiceRow(
            id=new_id(),
            billing_account_id=billing_account_id,
            stripe_invoice_id=stripe_invoice_id,
            amount_cents=amount_cents,
            currency=currency or "EUR",
            status=status,
            invoice_pdf_url=invoice_pdf_url,
            invoice_date=invoice_date or datetime.now(UTC).isoformat(),
            created_at=datetime.now(UTC).isoformat(),
        )
        return self._store.create_invoice(row)

    def list_invoices(self, *, billing_account_id: str) -> list[InvoiceRow]:
        return self._store.list_invoices(billing_account_id)


__all__ = ["InvoiceService"]
