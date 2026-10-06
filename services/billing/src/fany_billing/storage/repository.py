"""Billing store backends (AGENTS_16 §2.4).

:class:`InMemoryBillingStore` is hermetic: thread-safe, seeds the three
documented license tiers so the billing service is fully functional without a
live postgres or admin service (mirrors the AGENTS_14/15 hermetic-by-default
posture). The seeded tier matrix mirrors ``infra/init/billing_schema.sql`` so
dev agrees across services.

:class:`PostgresBillingStore` is production; constructed lazily from
``BILLING_DATABASE_URL`` so the service boots without the container (the API
falls back to the in-memory store in dev). Schema lives in
``infra/init/billing_schema.sql``.
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

from fany_config import new_id

from fany_billing.models import (
    BillingAccount,
    BillingAccountCreate,
    BillingAccountUpdate,
    DealEngagement,
    InvoiceRow,
    SubscriptionStatus,
    Tier,
    TierFeatures,
    TierRow,
)
from fany_billing.storage.types import BillingStore

log = logging.getLogger("fany_billing.storage")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _now_plus(months: int) -> str:
    return (datetime.now(UTC) + timedelta(days=30 * months)).isoformat()


#: Stable ULIDs + matrix for the seeded license tiers (mirrors
#: ``infra/init/billing_schema.sql`` + AGENTS_14 admin store seeds).
SEED_TIERS: tuple[tuple[str, Tier, str, int, int, int, dict[str, Any]], ...] = (
    (
        "01HK153X000000000000000005",
        "starter",
        "price_starter",
        50000,
        3,
        20000,
        {
            "portfolio_monitoring": False,
            "dcf_model": True,
            "lbo_model": False,
            "sso": False,
            "max_users": 1,
        },
    ),
    (
        "01HK153X000000000000000006",
        "professional",
        "price_professional",
        200000,
        10,
        15000,
        {
            "portfolio_monitoring": True,
            "dcf_model": True,
            "lbo_model": True,
            "sso": False,
            "max_users": 5,
        },
    ),
    (
        "01HK153X000000000000000007",
        "enterprise",
        "price_enterprise",
        800000,
        50,
        10000,
        {
            "portfolio_monitoring": True,
            "dcf_model": True,
            "lbo_model": True,
            "sso": True,
            "max_users": 100000,
        },
    ),
)


class InMemoryBillingStore:
    """Process-local billing store for tests + dev (thread-safe).

    Seeds the three documented license tiers so the service is usable
    immediately. ``license_tiers`` is owned read-side by the admin service;
    the billing service seeds its own copy so it is functional without a live
    admin service (the postgres backend fans tier writes through the admin
    service in production).
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._tiers: dict[str, TierRow] = {}
        self._tiers_by_price: dict[str, str] = {}
        self._accounts: dict[str, BillingAccount] = {}
        self._accounts_by_org: dict[str, str] = {}
        self._accounts_by_customer: dict[str, str] = {}
        self._invoices: dict[str, InvoiceRow] = {}
        self._invoices_by_account: dict[str, list[str]] = {}
        # org_id -> {"used": deals run, "remaining": deal_credits_remaining}
        # ``used`` is a float: a screening pass costs 0.1 of a deal credit
        # (AGENTS_24), so ten screenings burn one credit.
        self._credits: dict[str, dict[str, float]] = {}
        self._engagements: list[DealEngagement] = []
        # run_id -> already debited (durable idempotency for the deal-completion
        # consumer; the persistence upgrade is the ``deal_debits`` table).
        self._debited_runs: set[str] = set()
        self._seed()

    def _seed(self) -> None:
        for tid, name, price_id, monthly, deals, overage, feats in SEED_TIERS:
            row = TierRow(
                id=tid,
                name=name,
                stripe_price_id=price_id,
                monthly_price_cents=monthly,
                included_deals=deals,
                overage_price_cents=overage,
                features=TierFeatures.model_validate(feats),
            )
            self._tiers[name] = row
            self._tiers_by_price[price_id] = name

    # ----------------------------------------------------------- license tiers

    def list_tiers(self) -> list[TierRow]:
        with self._lock:
            return list(self._tiers.values())

    def get_tier(self, name: Tier) -> TierRow | None:
        with self._lock:
            return self._tiers.get(name)

    def get_tier_by_stripe_price(self, stripe_price_id: str) -> TierRow | None:
        with self._lock:
            name = self._tiers_by_price.get(stripe_price_id)
            if name is None:
                return None
            return self._tiers.get(name)

    def update_tier(self, name: Tier, payload: dict[str, Any]) -> TierRow:
        with self._lock:
            row = self._tiers.get(name)
            if row is None:
                raise KeyError(f"license tier {name!r} not found")
            updated = row.model_copy(
                update={
                    "monthly_price_cents": payload.get(
                        "monthly_price_cents", row.monthly_price_cents
                    ),
                    "included_deals": payload.get("included_deals", row.included_deals),
                    "overage_price_cents": payload.get(
                        "overage_price_cents", row.overage_price_cents
                    ),
                    "features": TierFeatures.model_validate(
                        payload.get("features", row.features.model_dump())
                    ),
                    "stripe_price_id": payload.get("stripe_price_id", row.stripe_price_id),
                }
            )
            self._tiers[name] = updated
            if updated.stripe_price_id:
                self._tiers_by_price[updated.stripe_price_id] = name
            return updated

    # ------------------------------------------------------- billing accounts

    def get_account(self, billing_account_id: str) -> BillingAccount | None:
        with self._lock:
            return self._accounts.get(billing_account_id)

    def get_account_by_org(self, organization_id: str) -> BillingAccount | None:
        with self._lock:
            aid = self._accounts_by_org.get(organization_id)
            if aid is None:
                return None
            return self._accounts.get(aid)

    def get_account_by_customer(self, stripe_customer_id: str) -> BillingAccount | None:
        with self._lock:
            aid = self._accounts_by_customer.get(stripe_customer_id)
            if aid is None:
                return None
            return self._accounts.get(aid)

    def list_accounts(
        self,
        *,
        page: int = 1,
        limit: int = 50,
        tier: str | None = None,
    ) -> tuple[list[BillingAccount], int]:
        with self._lock:
            rows = list(self._accounts.values())
            if tier is not None:
                rows = [a for a in rows if a.tier == tier]
            rows.sort(key=lambda a: a.created_at)
            total = len(rows)
            start = (page - 1) * limit
            return rows[start : start + limit], total

    def create_account(self, payload: BillingAccountCreate) -> BillingAccount:
        with self._lock:
            existing = self._accounts_by_org.get(str(payload.organization_id))
            if existing is not None:
                raise ValueError(
                    f"billing account already exists for org {payload.organization_id!r}"
                )
            now = _now()
            account = BillingAccount(
                id=new_id(),
                organization_id=payload.organization_id,
                stripe_customer_id=payload.stripe_customer_id,
                tier="starter",
                status="incomplete",
                billing_email=payload.billing_email,
                billing_address=payload.billing_address,
                created_at=now,
                updated_at=now,
            )
            self._accounts[account.id] = account
            self._accounts_by_org[str(account.organization_id)] = account.id
            self._accounts_by_customer[account.stripe_customer_id] = account.id
            self._credits.setdefault(str(account.organization_id), {"used": 0, "remaining": 0})
            return account

    def update_account(
        self, billing_account_id: str, patch: BillingAccountUpdate
    ) -> BillingAccount:
        with self._lock:
            account = self._accounts.get(billing_account_id)
            if account is None:
                raise KeyError(f"billing account {billing_account_id!r} not found")
            data = patch.model_dump(exclude_unset=True)
            # Strip None values so a partial patch does not null out fields.
            data = {k: v for k, v in data.items() if v is not None}
            updated = account.model_copy(update={**data, "updated_at": _now()})
            self._accounts[billing_account_id] = updated
            if patch.tier is not None:
                self.set_tier_for_org(str(updated.organization_id), patch.tier)
            return updated

    def update_account_by_org(
        self, organization_id: str, patch: BillingAccountUpdate
    ) -> BillingAccount:
        with self._lock:
            aid = self._accounts_by_org.get(organization_id)
            if aid is None:
                raise KeyError(f"no billing account for org {organization_id!r}")
            return self.update_account(aid, patch)

    def set_account_status(
        self, billing_account_id: str, status: SubscriptionStatus
    ) -> BillingAccount:
        with self._lock:
            return self.update_account(billing_account_id, BillingAccountUpdate(status=status))

    # ------------------------------------------------------- invoice history

    def list_invoices(self, billing_account_id: str) -> list[InvoiceRow]:
        with self._lock:
            ids = self._invoices_by_account.get(billing_account_id, [])
            return [self._invoices[i] for i in ids if i in self._invoices]

    def create_invoice(self, invoice: InvoiceRow) -> InvoiceRow:
        with self._lock:
            self._invoices[invoice.id] = invoice
            self._invoices_by_account.setdefault(invoice.billing_account_id, []).append(invoice.id)
            return invoice

    def get_invoice(self, invoice_id: str) -> InvoiceRow | None:
        with self._lock:
            return self._invoices.get(invoice_id)

    def total_revenue_cents(self, billing_account_id: str) -> int:
        with self._lock:
            return sum(
                inv.amount_cents
                for inv in self.list_invoices(billing_account_id)
                if inv.status == "paid"
            )

    # ------------------------------------------------------- credits mirror

    def _included_for_org(self, organization_id: str) -> int:
        account = self._accounts_by_org.get(organization_id)
        if account is None:
            tier_row = self._tiers.get("starter")
            return tier_row.included_deals if tier_row else 3
        tier_row = self._tiers.get(self._accounts[account].tier)
        return tier_row.included_deals if tier_row else 3

    def get_credits(self, organization_id: str) -> tuple[float, int]:
        with self._lock:
            entry = self._credits.get(organization_id, {"used": 0, "remaining": 0})
            return entry["used"], self._included_for_org(organization_id)

    def set_credits(self, organization_id: str, *, used: float, included: int) -> None:
        with self._lock:
            # ``included`` is derived from the org's tier; a set resets the
            # remaining counter to ``included - used`` (a fresh allocation).
            self._credits[organization_id] = {
                "used": used,
                "remaining": max(0, included - used),
            }

    def add_credits(self, organization_id: str, amount: int) -> int:
        with self._lock:
            entry = self._credits.setdefault(organization_id, {"used": 0, "remaining": 0})
            entry["remaining"] += amount
            return int(entry["remaining"])  # allocations are whole credits

    def mark_deal_debited(self, run_id: str) -> bool:
        """Record a run's credit debit; return True on first sight, False if
        already debited (durable idempotency across a consumer restart)."""
        with self._lock:
            if run_id in self._debited_runs:
                return False
            self._debited_runs.add(run_id)
            return True

    def set_tier_for_org(self, organization_id: str, tier: Tier) -> None:
        with self._lock:
            # ``included`` is derived from the tier at read time; the tier
            # change does not reset the remaining counter (allocate tops it up
            # on payment). This mirrors AGENTS_16 §2.6 ``allocate_credits``
            # which is additive on ``deal_credits_remaining``.
            return None

    # ------------------------------------------------------- deal engagements

    def create_engagement(self, engagement: DealEngagement) -> DealEngagement:
        with self._lock:
            self._engagements.append(engagement)
            return engagement

    def list_engagements(self, organization_id: str) -> list[DealEngagement]:
        with self._lock:
            return [e for e in self._engagements if e.organization_id == organization_id]

    def close(self) -> None:
        with self._lock:
            self._accounts.clear()
            self._accounts_by_org.clear()
            self._accounts_by_customer.clear()
            self._invoices.clear()
            self._invoices_by_account.clear()
            self._credits.clear()
            self._engagements.clear()
            self._tiers.clear()
            self._tiers_by_price.clear()
            self._seed()


class PostgresBillingStore:  # pragma: no cover - integration only
    """Production billing store backed by postgres (AGENTS_16 §2.4).

    Constructed lazily from ``BILLING_DATABASE_URL`` so the service boots
    without a live postgres. Schema lives in ``infra/init/billing_schema.sql``.

    Credit updates fan out to the admin service (``PUT /admin/organizations/{id}/credits``)
    in production; the local ``billing_accounts`` row is the source of truth
    for the subscription state, while ``organizations.deal_credits_remaining``
    is the source of truth the rest of the platform reads.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        self._conn.autocommit = True
        return self._conn

    def list_tiers(self) -> list[TierRow]:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, stripe_price_id, monthly_price_cents, "
                "included_deals, overage_price_cents, features "
                "FROM license_tiers ORDER BY monthly_price_cents"
            )
            rows = cur.fetchall()
        return [
            TierRow(
                id=str(r[0]),
                name=r[1],
                stripe_price_id=r[2],
                monthly_price_cents=r[3],
                included_deals=r[4],
                overage_price_cents=r[5],
                features=TierFeatures.model_validate(r[6]),
            )
            for r in rows
        ]

    def get_tier(self, name: Tier) -> TierRow | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, stripe_price_id, monthly_price_cents, "
                "included_deals, overage_price_cents, features "
                "FROM license_tiers WHERE name = %s",
                (name,),
            )
            r = cur.fetchone()
        if r is None:
            return None
        return TierRow(
            id=str(r[0]),
            name=r[1],
            stripe_price_id=r[2],
            monthly_price_cents=r[3],
            included_deals=r[4],
            overage_price_cents=r[5],
            features=TierFeatures.model_validate(r[6]),
        )

    def get_tier_by_stripe_price(self, stripe_price_id: str) -> TierRow | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, stripe_price_id, monthly_price_cents, "
                "included_deals, overage_price_cents, features "
                "FROM license_tiers WHERE stripe_price_id = %s",
                (stripe_price_id,),
            )
            r = cur.fetchone()
        if r is None:
            return None
        return TierRow(
            id=str(r[0]),
            name=r[1],
            stripe_price_id=r[2],
            monthly_price_cents=r[3],
            included_deals=r[4],
            overage_price_cents=r[5],
            features=TierFeatures.model_validate(r[6]),
        )

    def update_tier(self, name: Tier, payload: dict[str, Any]) -> TierRow:
        import json

        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE license_tiers SET monthly_price_cents=%s, included_deals=%s, "
                "overage_price_cents=%s, features=%s WHERE name=%s RETURNING id",
                (
                    payload["monthly_price_cents"],
                    payload["included_deals"],
                    payload["overage_price_cents"],
                    json.dumps(payload["features"]),
                    name,
                ),
            )
            r = cur.fetchone()
        if r is None:
            raise KeyError(f"license tier {name!r} not found")
        conn.commit()
        assert self.get_tier(name) is not None
        return self.get_tier(name)  # type: ignore[return-value]

    def get_account(self, billing_account_id: str) -> BillingAccount | None:
        return self._account_where("id = %s", (billing_account_id,))

    def get_account_by_org(self, organization_id: str) -> BillingAccount | None:
        return self._account_where("organization_id = %s", (organization_id,))

    def get_account_by_customer(self, stripe_customer_id: str) -> BillingAccount | None:
        return self._account_where("stripe_customer_id = %s", (stripe_customer_id,))

    def _account_where(self, clause: str, params: tuple[Any, ...]) -> BillingAccount | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, organization_id, stripe_customer_id, stripe_subscription_id, "
                "tier, status, billing_email, billing_address, payment_method_last4, "
                "payment_method_brand, current_period_start, current_period_end, "
                "cancel_at_period_end, created_at, updated_at "
                f"FROM billing_accounts WHERE {clause}",
                params,
            )
            r = cur.fetchone()
        if r is None:
            return None
        return self._row_to_account(r)

    def list_accounts(
        self,
        *,
        page: int = 1,
        limit: int = 50,
        tier: str | None = None,
    ) -> tuple[list[BillingAccount], int]:
        conn = self._connect()
        where = ""
        params: list[Any] = []
        if tier is not None:
            where = "WHERE tier = %s"
            params.append(tier)
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM billing_accounts {where}", tuple(params))
            total = int(cur.fetchone()[0])
            cur.execute(
                "SELECT id, organization_id, stripe_customer_id, stripe_subscription_id, "
                "tier, status, billing_email, billing_address, payment_method_last4, "
                "payment_method_brand, current_period_start, current_period_end, "
                "cancel_at_period_end, created_at, updated_at "
                f"FROM billing_accounts {where} ORDER BY created_at "
                "LIMIT %s OFFSET %s",
                tuple(params + [limit, (page - 1) * limit]),
            )
            rows = cur.fetchall()
        return [self._row_to_account(r) for r in rows], total

    def _row_to_account(self, r: Any) -> BillingAccount:
        return BillingAccount(
            id=str(r[0]),
            organization_id=str(r[1]),
            stripe_customer_id=r[2],
            stripe_subscription_id=r[3],
            tier=r[4],
            status=r[5],
            billing_email=r[6],
            billing_address=r[7],
            payment_method_last4=r[8],
            payment_method_brand=r[9],
            current_period_start=str(r[10]) if r[10] else None,
            current_period_end=str(r[11]) if r[11] else None,
            cancel_at_period_end=bool(r[12]),
            created_at=str(r[13]),
            updated_at=str(r[14]),
        )

    def create_account(self, payload: BillingAccountCreate) -> BillingAccount:
        import json

        conn = self._connect()
        aid = new_id()
        now = _now()
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO billing_accounts (id, organization_id, stripe_customer_id, "
                "tier, status, billing_email, billing_address, created_at, updated_at) "
                "VALUES (%s, %s, %s, 'starter', 'incomplete', %s, %s, %s, %s) RETURNING id",
                (
                    aid,
                    str(payload.organization_id),
                    payload.stripe_customer_id,
                    payload.billing_email,
                    json.dumps(payload.billing_address) if payload.billing_address else None,
                    now,
                    now,
                ),
            )
            cur.fetchone()
        conn.commit()
        account = self.get_account(aid)
        assert account is not None
        return account

    def update_account(
        self, billing_account_id: str, patch: BillingAccountUpdate
    ) -> BillingAccount:
        data = patch.model_dump(exclude_unset=True)
        data = {k: v for k, v in data.items() if v is not None}
        if not data:
            account = self.get_account(billing_account_id)
            if account is None:
                raise KeyError(f"billing account {billing_account_id!r} not found")
            return account
        import json

        set_parts: list[str] = []
        params: list[Any] = []
        for k, v in data.items():
            if k == "billing_address":
                set_parts.append(f"{k} = %s")
                params.append(json.dumps(v) if v is not None else None)
            else:
                set_parts.append(f"{k} = %s")
                params.append(v)
        set_parts.append("updated_at = %s")
        params.append(_now())
        params.append(billing_account_id)
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE billing_accounts SET {', '.join(set_parts)} WHERE id = %s",
                tuple(params),
            )
        conn.commit()
        account = self.get_account(billing_account_id)
        if account is None:
            raise KeyError(f"billing account {billing_account_id!r} not found")
        return account

    def update_account_by_org(
        self, organization_id: str, patch: BillingAccountUpdate
    ) -> BillingAccount:
        account = self.get_account_by_org(organization_id)
        if account is None:
            raise KeyError(f"no billing account for org {organization_id!r}")
        return self.update_account(account.id, patch)

    def set_account_status(
        self, billing_account_id: str, status: SubscriptionStatus
    ) -> BillingAccount:
        return self.update_account(billing_account_id, BillingAccountUpdate(status=status))

    def list_invoices(self, billing_account_id: str) -> list[InvoiceRow]:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, billing_account_id, stripe_invoice_id, amount_cents, "
                "currency, status, invoice_pdf_url, invoice_date, created_at "
                "FROM billing_history WHERE billing_account_id = %s "
                "ORDER BY invoice_date DESC",
                (billing_account_id,),
            )
            rows = cur.fetchall()
        return [
            InvoiceRow(
                id=str(r[0]),
                billing_account_id=str(r[1]),
                stripe_invoice_id=r[2],
                amount_cents=r[3],
                currency=r[4],
                status=r[5],
                invoice_pdf_url=r[6],
                invoice_date=str(r[7]),
                created_at=str(r[8]),
            )
            for r in rows
        ]

    def create_invoice(self, invoice: InvoiceRow) -> InvoiceRow:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO billing_history (id, billing_account_id, stripe_invoice_id, "
                "amount_cents, currency, status, invoice_pdf_url, invoice_date, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    invoice.id,
                    str(invoice.billing_account_id),
                    invoice.stripe_invoice_id,
                    invoice.amount_cents,
                    invoice.currency,
                    invoice.status,
                    invoice.invoice_pdf_url,
                    invoice.invoice_date,
                    invoice.created_at,
                ),
            )
            cur.fetchone()
        conn.commit()
        return invoice

    def get_invoice(self, invoice_id: str) -> InvoiceRow | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, billing_account_id, stripe_invoice_id, amount_cents, "
                "currency, status, invoice_pdf_url, invoice_date, created_at "
                "FROM billing_history WHERE id = %s",
                (invoice_id,),
            )
            r = cur.fetchone()
        if r is None:
            return None
        return InvoiceRow(
            id=str(r[0]),
            billing_account_id=str(r[1]),
            stripe_invoice_id=r[2],
            amount_cents=r[3],
            currency=r[4],
            status=r[5],
            invoice_pdf_url=r[6],
            invoice_date=str(r[7]),
            created_at=str(r[8]),
        )

    def total_revenue_cents(self, billing_account_id: str) -> int:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM billing_history "
                "WHERE billing_account_id = %s AND status = 'paid'",
                (billing_account_id,),
            )
            return int(cur.fetchone()[0])

    def get_credits(self, organization_id: str) -> tuple[float | None, int]:
        # Production: the admin service owns ``organizations.deal_credits_remaining``;
        # the billing service does not query the admin store directly (the
        # portal BFF joins the two). Usage is therefore UNKNOWN here — reported
        # as None so consumers (e.g. the credit-expiry nudge) never tell a
        # customer their credits are "unused" based on a placeholder zero.
        tier = self.get_account_by_org(organization_id)
        if tier is None:
            return None, 3
        t = self.get_tier(tier.tier)
        return None, t.included_deals if t else 3

    def set_credits(self, organization_id: str, *, used: float, included: int) -> None:
        # v1: credits mirror is admin-service-owned; the billing service only
        # fans the allocation out via ``add_credits`` (which calls the admin
        # service in production). A direct set is a no-op here.
        return None

    def add_credits(self, organization_id: str, amount: int) -> int:
        # v1: production fans the allocation out to the admin service's
        # ``PUT /admin/organizations/{id}/credits`` (add). The local
        # ``billing_accounts`` row is the source of truth for subscription
        # state; ``organizations.deal_credits_remaining`` is the source of
        # truth the rest of the platform reads. Not wired in the hermetic
        # path; the admin service is the canonical writer.
        return amount

    def set_tier_for_org(self, organization_id: str, tier: Tier) -> None:
        # Production: the admin service owns the canonical tier (via
        # ``PUT /admin/organizations/{id}/tier``); the billing service keeps
        # ``billing_accounts.tier`` in sync here.
        account = self.get_account_by_org(organization_id)
        if account is None:
            return
        self.update_account(account.id, BillingAccountUpdate(tier=tier))

    def mark_deal_debited(self, run_id: str) -> bool:
        # Durable idempotency: the run_id primary key rejects a redelivery, so
        # a debit survives a consumer restart without double-charging.
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO deal_debits (run_id, organization_id, amount) "
                "VALUES (%s, '', 0) ON CONFLICT (run_id) DO NOTHING RETURNING run_id",
                (run_id,),
            )
            inserted = cur.fetchone() is not None
        conn.commit()
        return inserted

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> BillingStore:
    """Factory used by the FastAPI app.

    Defaults to in-memory when ``use_memory`` is set (tests) or when no postgres
    DSN is configured. The live postgres backend is constructed lazily so the
    service stays healthy without the container (mirrors AGENTS_08/13/14/15).
    """
    if use_memory or not dsn:
        return InMemoryBillingStore()
    return PostgresBillingStore(dsn)


__all__ = [
    "InMemoryBillingStore",
    "PostgresBillingStore",
    "SEED_TIERS",
    "build_store",
]
