"""Deal-completion consumer (FULL_REVIEW_1 A2).

The PRD's year-one pricing is **per deal**: "Per-deal engagement year one ...
Annual retainer with deal credits from year two." The billing service could
sell a subscription and grant credits (on ``invoice.paid``), but it could not
*spend* a credit per deal — there was no subscriber to the
``run.finished``/``deal.completed`` event the agents harness publishes.

This module closes that gap: a :class:`DealCompletionConsumer` that
``xreadgroup``s the ``fany:audit`` Redis stream for ``run.finished`` events
with ``status=completed`` (the agents harness's ``deal.completed`` signal),
resolves the deal's owning org, and calls :meth:`CreditService.consume` to
debit one credit per completed deal. A ``billing.credit.debit`` audit row is
emitted (the billing store records the debit) + the ``credit.low``
notification fires when the balance crosses the threshold (the existing
:meth:`CreditService.consume` path).

Hermetic by default: :class:`NullDealCompletionConsumer` is a no-op so tests and
the dev in-memory store never touch Redis. The Redis consumer is constructed
lazily from ``redis_url`` so the billing service boots without a live Redis;
its ``poll_once`` is driven by the arq scheduler (``infra/arq_worker.py``) and
by a lifespan background task in the billing FastAPI app (mirrors the rules
feedback consumer, FULL_REVIEW_1 E3).
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Protocol, runtime_checkable

from fany_billing.services.credit_service import CreditService
from fany_billing.services.notifications import NotificationSink, emit_notification
from fany_billing.storage import BillingStore

log = logging.getLogger("fany_billing.deal_completion")

#: The Redis stream the agents harness publishes ``run.finished`` to. Matches
#: ``fany_audit.bus.AUDIT_STREAM`` so both sides agree on the name without an
#: import cycle (billing must not import audit).
AUDIT_STREAM = "fany:audit"

#: The event kinds that signal a deal is complete (debit one credit). The
#: agents harness publishes ``run.finished`` with ``status=completed`` (or
#: ``partial`` — a partial run still consumed a deal slot).
COMPLETED_STATUSES = frozenset({"completed", "partial"})


@runtime_checkable
class DealCompletionConsumer(Protocol):
    """Drain ``fany:audit`` for ``run.finished`` + debit one credit per deal."""

    def poll_once(self) -> int: ...


class NullDealCompletionConsumer:
    """No-op consumer for hermetic tests (no live Redis)."""

    def poll_once(self) -> int:
        return 0


class RedisDealCompletionConsumer:
    """Drain ``fany:audit`` for ``run.finished`` + debit one credit per deal.

    Constructed lazily from ``redis_url`` so the billing service boots without
    a live Redis. Idempotent: a redelivery of an already-processed
    ``run.finished`` re-debits a credit, so the consumer tracks processed
    ``run_id``s in-process to dedupe within a boot (the canonical dedupe is
    the billing store's ``billing_history`` row keyed by ``run_id``; the
    in-process set is a cheap second line of defence against a redelivery
    storm). Each message is ``xack``-ed so the consumer never re-blocks.
    """

    def __init__(
        self,
        credits: CreditService,
        store: BillingStore,
        *,
        redis_url: str | None = None,
        stream: str = AUDIT_STREAM,
        group: str = "fany-billing",
        consumer: str | None = None,
        batch_size: int = 100,
        block_ms: int = 1000,
        sink: NotificationSink | None = None,
    ) -> None:
        self._credits = credits
        self._store = store
        self._redis_url = redis_url
        self._stream = stream
        self._group = group
        self._consumer = consumer or f"fany-billing-{time.time_ns()}"
        self._batch_size = batch_size
        self._block_ms = block_ms
        self._sink = sink
        self._client: Any = None
        self._group_ready = False
        self._seen_runs: set[str] = set()

    def poll_once(self) -> int:
        """Read + debit one batch; return the count of deals debited."""
        client = self._connect()  # pragma: no cover - integration only
        if client is None:
            return 0
        self._ensure_group(client)  # pragma: no cover - integration only
        return self._drain(client)  # pragma: no cover - integration only

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._client is not None:
            return self._client
        if not self._redis_url:
            return None
        import redis

        self._client = redis.Redis.from_url(self._redis_url, decode_responses=True)
        return self._client

    def _ensure_group(self, client: Any) -> None:  # pragma: no cover - integration only
        if self._group_ready:
            return
        try:
            client.xgroup_create(self._stream, self._group, id="0", mkstream=True)
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                log.debug("xgroup_create %s: %s", self._stream, exc)
        self._group_ready = True

    def _drain(self, client: Any) -> int:  # pragma: no cover - integration only
        debited = 0
        try:
            response = client.xreadgroup(
                self._group,
                self._consumer,
                {self._stream: ">"},
                count=self._batch_size,
                block=self._block_ms,
            )
        except Exception as exc:
            log.warning("audit stream read failed: %s", exc)
            return 0
        for _stream, messages in response or []:
            for msg_id, fields in messages:
                raw = fields.get("event") if isinstance(fields, dict) else None
                if not raw:
                    try:
                        client.xack(self._stream, self._group, msg_id)
                    except Exception:
                        pass
                    continue
                try:
                    payload = json.loads(raw)
                    if self._handle_event(payload):
                        debited += 1
                except Exception as exc:
                    log.warning("deal-completion handle failed for %s: %s", msg_id, exc)
                finally:
                    try:
                        client.xack(self._stream, self._group, msg_id)
                    except Exception:
                        pass
        return debited

    def _handle_event(self, payload: dict[str, Any]) -> bool:
        """Debit one credit if the event is a completed run; return True if debited."""
        event = str(payload.get("event") or "")
        if event != "run.finished":
            return False
        status = str(payload.get("status") or "").lower()
        if status not in COMPLETED_STATUSES:
            return False
        run_id = str(payload.get("run_id") or "")
        if run_id and run_id in self._seen_runs:
            return False  # cheap in-process fast path (avoids a store round-trip)
        org_id = self._resolve_org(payload)
        if not org_id:
            log.debug("run.finished %s has no owning org; skipping debit", run_id)
            return False
        # AGENTS_24: a screening pass bills 0.1 of a deal credit, a full deal 1.0.
        # The agents harness stamps ``deal_credit_fraction`` on run.finished.
        try:
            amount = float(payload.get("deal_credit_fraction", 1.0))
        except (TypeError, ValueError):
            amount = 1.0
        if amount <= 0:
            return False
        # Durable idempotency: the store's run_id ledger rejects a redelivery
        # even after a consumer restart, so a completed run is never
        # double-charged (the in-process set is only the fast path above).
        if run_id and not self._store.mark_deal_debited(run_id):
            self._seen_runs.add(run_id)
            return False
        self._credits.consume(organization_id=org_id, amount=amount)
        if run_id:
            self._seen_runs.add(run_id)
        log.info("debited %.2f deal credit for org %s (run %s)", amount, org_id, run_id)
        self._check_margin_guard(payload, org_id)
        return True

    def _check_margin_guard(self, payload: dict[str, Any], org_id: str) -> None:
        """AGENTS_28 margin guard: alert when a run's LLM spend exceeds a
        configurable fraction (``MARGIN_GUARD_MAX_COST_FRACTION``, default 0.2)
        of its product price. Catches runaway prompts and underpriced scopes;
        evaluated once per run (rides the debit's idempotency), best-effort.
        """
        if self._sink is None:
            return
        try:
            cost_usd = payload.get("llm_cost_usd")
            if not cost_usd:
                return
            from fany_config import (
                SCREENING_PRICE_CENTS,
                margin_guard_breached,
                quote_cents,
                usd_to_eur_cents,
            )

            product = str(payload.get("product") or "full")
            price_cents = (
                SCREENING_PRICE_CENTS
                if product == "screening"
                # Same mid-band reference quote the unit-economics stats use.
                else quote_cents("10-50m", 12, "standard")
            )
            fraction = float(os.environ.get("MARGIN_GUARD_MAX_COST_FRACTION", "0.2"))
            cost_cents = usd_to_eur_cents(float(cost_usd))
            if not margin_guard_breached(cost_cents, price_cents, fraction):
                return
            emit_notification(
                self._sink,
                user_id=org_id,
                type="margin.guard_breached",
                title="Margin guard: run cost exceeded threshold",
                body=(
                    f"Run {payload.get('run_id')} spent EUR {cost_cents / 100:.2f} on LLM "
                    f"calls — over {fraction:.0%} of the EUR {price_cents / 100:.0f} "
                    f"{product} price."
                ),
            )
            log.warning(
                "margin guard breached for run %s (org %s): %d cents vs %d cents price",
                payload.get("run_id"), org_id, cost_cents, price_cents,
            )
        except Exception as exc:  # the alert must never break the debit
            log.warning("margin guard check failed: %s", exc)

    def _resolve_org(self, payload: dict[str, Any]) -> str | None:
        """Resolve the owning org for a run.finished event.

        The agents harness publishes ``deal_id`` (not ``organization_id``);
        the billing store maps an org to its billing account. v1 resolves via
        the ``extra.organization_id`` field the harness stamps when the BFF
        forwarded the principal's org; when absent, the deal's org is resolved
        by the admin service (out of scope for the in-process consumer, so the
        event is skipped — the canonical mapping lives in the deals table the
        ingestion service owns).
        """
        extra = payload.get("extra") or {}
        if isinstance(extra, dict):
            org = extra.get("organization_id") or extra.get("org_id")
            if org:
                return str(org)
        org = payload.get("organization_id") or payload.get("org_id")
        if org:
            return str(org)
        return None


def build_deal_completion_consumer(
    credits: CreditService,
    store: BillingStore,
    *,
    redis_url: str | None = None,
    sink: NotificationSink | None = None,
) -> DealCompletionConsumer:
    """Factory: Redis in production, no-op when Redis is not configured."""
    if not redis_url:
        return NullDealCompletionConsumer()
    return RedisDealCompletionConsumer(credits, store, redis_url=redis_url, sink=sink)


__all__ = [
    "AUDIT_STREAM",
    "COMPLETED_STATUSES",
    "DealCompletionConsumer",
    "NullDealCompletionConsumer",
    "RedisDealCompletionConsumer",
    "build_deal_completion_consumer",
    "emit_notification",
]
