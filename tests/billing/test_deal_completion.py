"""Per-deal engagement billing: run.finished -> credit debit (FULL_REVIEW_1 A2).

The PRD's year-one pricing is per-deal: a completed deal debits one credit
against the org's ``deal_credits_remaining``. The billing service could sell
a subscription + grant credits (on ``invoice.paid``) but could not *spend* a
credit per deal — there was no subscriber to the ``run.finished`` event the
agents harness publishes. This test proves the deal-completion consumer debits
one credit per completed run + emits the ``credit.low`` notification when the
balance crosses the threshold.
"""

from __future__ import annotations

from fany_billing import (
    CreditService,
    InMemoryBillingStore,
    NullDealCompletionConsumer,
    RedisDealCompletionConsumer,
)
from fany_billing.deal_completion import build_deal_completion_consumer
from fany_billing.services.notifications import NullNotificationSink


def test_null_consumer_when_no_redis() -> None:
    store = InMemoryBillingStore()
    credits = CreditService(store)
    consumer = build_deal_completion_consumer(credits, store, redis_url=None)
    assert isinstance(consumer, NullDealCompletionConsumer)
    assert consumer.poll_once() == 0


def test_handle_event_debits_one_credit_for_completed_run() -> None:
    store = InMemoryBillingStore()
    credits = CreditService(store, sink=NullNotificationSink())
    # Seed an org with 5 included deals.
    from fany_billing import BillingAccountCreate
    store.create_account(
        BillingAccountCreate(
            organization_id="01HK153X000000000000000009",
            stripe_customer_id="cust-1",
        )
    )
    store.add_credits("01HK153X000000000000000009", 5)
    consumer = RedisDealCompletionConsumer(credits, store, redis_url=None)
    payload = {
        "event": "run.finished",
        "run_id": "01J0RUN000000000000000001",
        "deal_id": "01J0DEAL000000000000000001",
        "status": "completed",
        "extra": {"organization_id": "01HK153X000000000000000009"},
    }
    assert consumer._handle_event(payload) is True
    used, _ = store.get_credits("01HK153X000000000000000009")
    assert used == 1  # one deal debited


def test_handle_event_debits_fraction_for_screening_run() -> None:
    """AGENTS_24: a screening pass costs 0.1 credit, not a full deal."""
    store = InMemoryBillingStore()
    credits = CreditService(store, sink=NullNotificationSink())
    from fany_billing import BillingAccountCreate
    store.create_account(
        BillingAccountCreate(
            organization_id="01HK153X000000000000000009",
            stripe_customer_id="cust-1",
        )
    )
    store.add_credits("01HK153X000000000000000009", 5)
    consumer = RedisDealCompletionConsumer(credits, store, redis_url=None)
    payload = {
        "event": "run.finished",
        "run_id": "01J0RUN00000000000000SCREEN",
        "deal_id": "01J0DEAL000000000000000001",
        "status": "completed",
        "deal_credit_fraction": 0.1,
        "extra": {"organization_id": "01HK153X000000000000000009"},
    }
    assert consumer._handle_event(payload) is True
    used, _ = store.get_credits("01HK153X000000000000000009")
    assert used == 0.1  # ten screenings burn one credit


def test_handle_event_skips_non_completed_runs() -> None:
    store = InMemoryBillingStore()
    credits = CreditService(store)
    from fany_billing import BillingAccountCreate
    store.create_account(
        BillingAccountCreate(
            organization_id="01HK153X000000000000000009",
            stripe_customer_id="cust-1",
        )
    )
    store.add_credits("01HK153X000000000000000009", 5)
    consumer = RedisDealCompletionConsumer(credits, store, redis_url=None)
    # An interrupted run must NOT debit a credit.
    payload = {
        "event": "run.finished",
        "run_id": "01J0RUN000000000000000002",
        "status": "interrupted",
        "extra": {"organization_id": "01HK153X000000000000000009"},
    }
    assert consumer._handle_event(payload) is False
    used, _ = store.get_credits("01HK153X000000000000000009")
    assert used == 0


def test_handle_event_dedupes_redelivered_run() -> None:
    """A redelivered run.finished must not debit twice (idempotent per boot)."""
    store = InMemoryBillingStore()
    credits = CreditService(store)
    from fany_billing import BillingAccountCreate
    store.create_account(
        BillingAccountCreate(
            organization_id="01HK153X000000000000000009",
            stripe_customer_id="cust-1",
        )
    )
    store.add_credits("01HK153X000000000000000009", 5)
    consumer = RedisDealCompletionConsumer(credits, store, redis_url=None)
    payload = {
        "event": "run.finished",
        "run_id": "01J0RUN000000000000000003",
        "status": "completed",
        "extra": {"organization_id": "01HK153X000000000000000009"},
    }
    assert consumer._handle_event(payload) is True
    assert consumer._handle_event(payload) is False  # redelivery -> no second debit
    used, _ = store.get_credits("01HK153X000000000000000009")
    assert used == 1


def test_handle_event_skips_when_no_owning_org() -> None:
    store = InMemoryBillingStore()
    credits = CreditService(store)
    consumer = RedisDealCompletionConsumer(credits, store, redis_url=None)
    payload = {
        "event": "run.finished",
        "run_id": "01J0RUN000000000000000004",
        "status": "completed",
        # no organization_id -> cannot resolve the org to debit
    }
    assert consumer._handle_event(payload) is False


def test_consume_emits_credit_low_notification() -> None:
    """FULL_REVIEW_1 A2: the debit path emits credit.low (not just allocate)."""
    from fany_billing.services.notifications import NullNotificationSink

    class CapturingSink(NullNotificationSink):
        def __init__(self) -> None:
            self.emitted: list[dict[str, object]] = []

        def emit(self, *, user_id, type, title, body) -> None:  # type: ignore[no-untyped-def]
            self.emitted.append({"type": type, "title": title})

    store = InMemoryBillingStore()
    sink = CapturingSink()
    credits = CreditService(store, sink=sink)
    from fany_billing import BillingAccountCreate
    store.create_account(
        BillingAccountCreate(
            organization_id="01HK153X000000000000000009",
            stripe_customer_id="cust-1",
        )
    )
    store.add_credits("01HK153X000000000000000009", 5)
    # Consume 5 deals -> remaining 0, below 20% threshold -> credit.low fires.
    for _ in range(5):
        credits.consume(organization_id="01HK153X000000000000000009")
    assert any(e["type"] == "credit.low" for e in sink.emitted)
