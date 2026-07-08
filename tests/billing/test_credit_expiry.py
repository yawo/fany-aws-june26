"""AGENTS_29.2 — credit-expiry nudge sweep."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fany_billing import BillingAccountCreate, BillingAccountUpdate
from fany_billing.services.credit_expiry import sweep_expiring_credits
from fany_billing.services.notifications import NullNotificationSink
from fany_billing.storage import InMemoryBillingStore

ORG = "01HK153X000000000000000009"
NOW = datetime(2026, 7, 8, tzinfo=UTC)


class CapturingSink(NullNotificationSink):
    def __init__(self) -> None:
        self.emitted: list[dict[str, str | None]] = []

    def emit(self, *, user_id, type, title, body) -> None:  # type: ignore[no-untyped-def]
        self.emitted.append({"user_id": user_id, "type": type, "body": body})


def _account(store: InMemoryBillingStore, *, days: int, status: str = "active") -> None:
    store.create_account(
        BillingAccountCreate(organization_id=ORG, stripe_customer_id="cust-1")
    )
    end = (NOW + timedelta(days=days)).isoformat()
    store.update_account_by_org(
        ORG, BillingAccountUpdate(status=status, current_period_end=end)  # type: ignore[arg-type]
    )


def test_nudges_when_credits_expire_inside_window() -> None:
    store = InMemoryBillingStore()
    sink = CapturingSink()
    _account(store, days=5)
    store.add_credits(ORG, 3)  # 3 unused, expiring in 5 days

    emitted = sweep_expiring_credits(store, sink, now=NOW)

    assert len(emitted) == 1
    assert sink.emitted[0]["type"] == "credit.expiring"
    assert "3 deal credit" in str(sink.emitted[0]["body"])


def test_exactly_one_nudge_on_repeat_sweep() -> None:
    store = InMemoryBillingStore()
    sink = CapturingSink()
    _account(store, days=5)
    store.add_credits(ORG, 3)
    seen: set[tuple[str, str]] = set()

    sweep_expiring_credits(store, sink, now=NOW, already_nudged=seen)
    sweep_expiring_credits(store, sink, now=NOW, already_nudged=seen)

    assert len(sink.emitted) == 1  # the gate: exactly one nudge


def test_no_nudge_outside_window() -> None:
    store = InMemoryBillingStore()
    sink = CapturingSink()
    _account(store, days=40)  # period end well beyond the 14-day window
    store.add_credits(ORG, 3)

    assert sweep_expiring_credits(store, sink, now=NOW) == []


def test_no_nudge_when_all_credits_used() -> None:
    store = InMemoryBillingStore()
    sink = CapturingSink()
    _account(store, days=5)
    store.add_credits(ORG, 3)
    store.set_credits(ORG, used=3, included=3)  # nothing left to forfeit

    assert sweep_expiring_credits(store, sink, now=NOW) == []


def test_no_nudge_for_inactive_account() -> None:
    store = InMemoryBillingStore()
    sink = CapturingSink()
    _account(store, days=5, status="canceled")
    store.add_credits(ORG, 3)

    assert sweep_expiring_credits(store, sink, now=NOW) == []
