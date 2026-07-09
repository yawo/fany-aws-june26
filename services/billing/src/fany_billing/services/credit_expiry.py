"""Credit-expiry nudge sweep (AGENTS_29.2 — renewal instrumentation).

Retainer deal credits do not roll over: whatever an org has not used by its
subscription's ``current_period_end`` is forfeited. This sweep warns an org,
once per period, that it is about to lose credits it paid for — the
counter-intuitive retention mechanic the review names (funds renew retainers
they *used*; hiding breakage optimises one quarter and loses year three).

Pure decision over data that already exists (``BillingAccount.current_period_end``
+ the credits mirror) plus a best-effort ``credit.expiring`` emit through the
existing notification sink. No new data model — the review's "needs new credit
models" blocker was wrong; the fields were already there.

# ponytail: in-memory dedup — a billing restart could re-nudge an org once for
# the same period. Acceptable for a reminder; promote the ``already_nudged`` set
# to a store marker (mirror ``mark_deal_debited``) if double-nudges ever matter.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fany_billing.services.notifications import NotificationSink, emit_notification
from fany_billing.storage import BillingStore

log = logging.getLogger("fany_billing.credit_expiry")

#: How far ahead of ``current_period_end`` to start nudging.
DEFAULT_WINDOW_DAYS = 14

_ACTIVE_STATUSES = {"active", "trialing"}


def _parse_period_end(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def sweep_expiring_credits(
    store: BillingStore,
    sink: NotificationSink,
    *,
    now: datetime | None = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    already_nudged: set[tuple[str, str]] | None = None,
) -> list[tuple[str, str]]:
    """Emit one ``credit.expiring`` nudge per org with unused credits expiring soon.

    Returns the ``(organization_id, current_period_end)`` keys nudged this call.
    ``already_nudged`` (if supplied) is read and updated so a re-run inside the
    same period emits nothing — the gate's "exactly one nudge".
    """
    now = now or datetime.now(UTC)
    seen = already_nudged if already_nudged is not None else set()
    emitted: list[tuple[str, str]] = []

    page = 1
    while True:
        accounts, total = store.list_accounts(page=page, limit=100)
        if not accounts:
            break
        for acct in accounts:
            if acct.status not in _ACTIVE_STATUSES:
                continue
            end = _parse_period_end(acct.current_period_end)
            if end is None:
                continue
            days_left = (end - now).total_seconds() / 86400.0
            if days_left < 0 or days_left > window_days:
                continue
            used, included = store.get_credits(acct.organization_id)
            if used is None:
                # The store can't report usage (production: the admin service
                # owns the counter). Never claim credits are "expiring unused"
                # on a guess — skip until real usage is wired in.
                continue
            remaining = included - used
            if remaining <= 0:
                continue
            key = (acct.organization_id, acct.current_period_end or "")
            if key in seen:
                continue
            seen.add(key)
            emit_notification(
                sink,
                user_id=acct.organization_id,
                type="credit.expiring",
                title="Deal credits expiring soon",
                body=(
                    f"{remaining:g} deal credit(s) expire on {end.date().isoformat()}. "
                    "Book a deal before then to use them."
                ),
            )
            emitted.append(key)
        if page * 100 >= total:
            break
        page += 1

    if emitted:
        log.info("credit-expiry sweep nudged %d org(s)", len(emitted))
    return emitted


__all__ = ["DEFAULT_WINDOW_DAYS", "sweep_expiring_credits"]
