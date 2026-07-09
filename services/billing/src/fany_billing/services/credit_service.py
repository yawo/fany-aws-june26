"""Credit allocation service (AGENTS_16 §2.6).

Allocates deal credits when an invoice is paid. The billing store keeps a
hermetic credits mirror (``credits_by_org``); the postgres backend fans the
allocation out to the admin service (``PUT /admin/organizations/{id}/credits``)
in production — ``organizations.deal_credits_remaining`` is the canonical value
the rest of the platform reads.

Also emits the ``credit.low`` notification (AGENTS_16 §2.10) when the remaining
credits drop below 20% of the tier's included deals.
"""

from __future__ import annotations

import logging

from fany_billing.services.notifications import NotificationSink, emit_notification
from fany_billing.storage import BillingStore

log = logging.getLogger("fany_billing.credit")


class CreditService:
    """Allocate deal credits on payment (AGENTS_16 §2.6 + §2.10)."""

    def __init__(
        self,
        store: BillingStore,
        sink: NotificationSink | None = None,
    ) -> None:
        self._store = store
        self._sink = sink

    def allocate(
        self,
        *,
        organization_id: str,
        amount: int,
        org_admin_user_id: str | None = None,
    ) -> int:
        """Add ``amount`` deal credits to an org; return the new included total."""
        new_included = self._store.add_credits(organization_id, amount)
        if self._sink is not None:
            _, included = self._store.get_credits(organization_id)
            if included > 0 and new_included < included * 0.2:
                emit_notification(
                    self._sink,
                    user_id=org_admin_user_id,
                    type="credit.low",
                    title="Credits Running Low",
                    body=f"You have {new_included} deal credits remaining.",
                )
        return new_included

    def consume(self, *, organization_id: str, amount: float = 1) -> float:
        """Mark ``amount`` deals as used against the included total.

        FULL_REVIEW_1 A2: the per-deal engagement billing path. The agents
        harness publishes ``run.finished`` (status=completed) to the
        ``fany:audit`` stream; the billing service's deal-completion consumer
        (see :class:`DealCompletionConsumer`) calls this to debit one credit
        per completed deal. Mirrors :meth:`allocate`'s low-balance notification
        so the ``credit.low`` fan-out fires on the debit path too, not just on
        allocation.
        """
        used, included = self._store.get_credits(organization_id)
        new_used = (used or 0.0) + amount
        self._store.set_credits(organization_id, used=new_used, included=included)
        if self._sink is not None and included > 0:
            remaining = max(0, included - new_used)
            if remaining < included * 0.2:
                emit_notification(
                    self._sink,
                    user_id=organization_id,
                    type="credit.low",
                    title="Credits Running Low",
                    body=f"You have {remaining} deal credits remaining.",
                )
        return new_used

    def remaining(self, *, organization_id: str) -> float:
        used, included = self._store.get_credits(organization_id)
        return max(0.0, included - (used or 0.0))


__all__ = ["CreditService"]
