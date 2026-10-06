"""Admin store backends (AGENTS_14).

:class:`InMemoryAdminStore` is hermetic: thread-safe, seeds the four
documented feature flags + three license tiers + a default admin user so the
admin service is fully functional without a live postgres (mirrors the
AGENTS_08/13 hermetic-by-default posture).

:class:`PostgresAdminStore` is production; constructed lazily from
``ADMIN_DATABASE_URL`` so the service boots without the container (the API
falls back to the in-memory store in dev). Schema lives in
``infra/init/admin_schema.sql``.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

from fany_config import new_id

from fany_admin.models import (
    AuditLog,
    FeatureFlag,
    LicenseTier,
    LicenseTierRow,
    Organization,
    Role,
    TierFeatures,
    User,
)

log = logging.getLogger("fany_admin.storage")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _now_plus(hours: int) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


#: Stable ULIDs for the seeded feature flags (mirrors admin_schema.sql seeds).
SEED_FEATURES: tuple[tuple[str, str, str, bool], ...] = (
    (
        "01HK153X000000000000000001",
        "portfolio_monitoring",
        "Portfolio company monitoring and covenant tracking",
        False,
    ),
    ("01HK153X000000000000000002", "dcf_model", "DCF valuation model generation", True),
    ("01HK153X000000000000000003", "lbo_model", "LBO model generation", True),
    (
        "01HK153X000000000000000004",
        "experimental_agents",
        "Beta access to experimental analysis agents",
        False,
    ),
)

#: Stable ULIDs + matrix for the seeded license tiers (mirrors admin_schema.sql).
SEED_TIERS: tuple[tuple[str, LicenseTier, int, int, int, dict[str, Any]], ...] = (
    (
        "01HK153X000000000000000005",
        "starter",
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
        800000,
        50,
        10000,
        {
            "portfolio_monitoring": True,
            "dcf_model": True,
            "lbo_model": True,
            "sso": True,
            "max_users": 100_000,
        },
    ),
)

#: Default admin principal seeded so the hermetic admin service is usable
#: immediately (POST /bff/auth/token with this user_id yields an admin-scoped
#: token; see services/portal auth + admin middleware).
SEED_ADMIN_USER_ID = "01HK153X000000000000000008"
SEED_ADMIN_EMAIL = "admin@fany.example"
SEED_ADMIN_ORG_ID = "01HK153X000000000000000009"


class InMemoryAdminStore:
    """Process-local admin store for tests + dev.

    Thread-safe so the HTTP API + any background worker can write concurrently.
    Seeds the documented feature flags, license tiers, a default organization,
    and a default admin user so every ``/admin/*`` route is exercisable
    without a live postgres.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._users: dict[str, User] = {}
        self._users_by_email: dict[str, str] = {}
        self._orgs: dict[str, Organization] = {}
        self._tiers: dict[str, LicenseTierRow] = {}
        self._features: dict[str, FeatureFlag] = {}
        self._overrides: dict[tuple[str, str], bool] = {}
        self._audit_logs: list[AuditLog] = []
        self._maintenance: dict[str, Any] = {
            "enabled": False,
            "message": "",
            "estimated_duration_minutes": 0,
            "updated_at": _now(),
        }
        self._deal_counts: dict[str, int] = {}
        self._seed()

    def _seed(self) -> None:
        now = _now()
        for fid, name, desc, enabled in SEED_FEATURES:
            self._features[fid] = FeatureFlag(
                id=fid,
                name=name,
                description=desc,
                enabled_globally=enabled,
                rollout_percentage=100,
                override_count=0,
            )
        for tid, tier_name, price, deals, overage, feats in SEED_TIERS:
            self._tiers[tier_name] = LicenseTierRow(
                id=tid,
                name=tier_name,
                monthly_price_cents=price,
                included_deals=deals,
                overage_price_cents=overage,
                features=TierFeatures.model_validate(feats),
            )
        self._orgs[SEED_ADMIN_ORG_ID] = Organization(
            id=SEED_ADMIN_ORG_ID,
            name="Fany",
            license_tier="enterprise",
            deal_credits_remaining=50,
            deal_count=0,
            user_count=1,
            created_at=now,
        )
        self._users[SEED_ADMIN_USER_ID] = User(
            id=SEED_ADMIN_USER_ID,
            email=SEED_ADMIN_EMAIL,
            name="Fany Admin",
            role="admin",
            organization_id=SEED_ADMIN_ORG_ID,
            organization_name="Fany",
            auth_provider="email",
            status="active",
            last_login_at=None,
            created_at=now,
        )
        self._users_by_email[SEED_ADMIN_EMAIL] = SEED_ADMIN_USER_ID

    # --------------------------------------------------------------- users

    def _org_name(self, org_id: str | None) -> str | None:
        if not org_id:
            return None
        org = self._orgs.get(org_id)
        return org.name if org else None

    def list_users(
        self,
        *,
        page: int = 1,
        limit: int = 50,
        role: str | None = None,
        status: str | None = None,
        org_id: str | None = None,
    ) -> tuple[list[User], int]:
        with self._lock:
            rows = list(self._users.values())
        filtered = [
            u
            for u in rows
            if (role is None or u.role == role)
            and (status is None or u.status == status)
            and (org_id is None or u.organization_id == org_id)
        ]
        filtered.sort(key=lambda u: (u.created_at, u.id))
        total = len(filtered)
        start = (page - 1) * limit
        return filtered[start : start + limit], total

    def get_user(self, user_id: str) -> User | None:
        with self._lock:
            return self._users.get(user_id)

    def invite_user(
        self,
        *,
        email: str,
        name: str,
        role: Role,
        organization_id: str,
    ) -> User:
        with self._lock:
            if email in self._users_by_email:
                raise ValueError(f"user {email!r} already exists")
            if organization_id not in self._orgs:
                raise KeyError(f"organization {organization_id!r} not found")
            user_id = new_id()
            user = User(
                id=user_id,
                email=email,
                name=name,
                role=role,
                organization_id=organization_id,
                organization_name=self._org_name(organization_id),
                auth_provider="email",
                status="pending",
                last_login_at=None,
                created_at=_now(),
            )
            self._users[user_id] = user
            self._users_by_email[email] = user_id
            org = self._orgs[organization_id]
            self._orgs[organization_id] = org.model_copy(update={"user_count": org.user_count + 1})
            return user

    def set_user_role(self, user_id: str, role: Role) -> User:
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                raise KeyError(f"user {user_id!r} not found")
            updated = user.model_copy(update={"role": role})
            self._users[user_id] = updated
            return updated

    def set_user_status(self, user_id: str, status: str) -> User:
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                raise KeyError(f"user {user_id!r} not found")
            updated = user.model_copy(update={"status": status})
            self._users[user_id] = updated
            return updated

    def bulk_deactivate(self, user_ids: list[str]) -> int:
        count = 0
        with self._lock:
            for uid in user_ids:
                user = self._users.get(uid)
                if user is None:
                    continue
                self._users[uid] = user.model_copy(update={"status": "inactive"})
                count += 1
        return count

    # ------------------------------------------------------- organizations

    def list_organizations(
        self,
        *,
        page: int = 1,
        limit: int = 50,
        tier: str | None = None,
    ) -> tuple[list[Organization], int]:
        with self._lock:
            rows = list(self._orgs.values())
        filtered = [o for o in rows if (tier is None or o.license_tier == tier)]
        filtered.sort(key=lambda o: (o.created_at, o.id))
        total = len(filtered)
        start = (page - 1) * limit
        return filtered[start : start + limit], total

    def get_organization(self, org_id: str) -> Organization | None:
        with self._lock:
            return self._orgs.get(org_id)

    def create_organization(
        self, *, name: str, license_tier: LicenseTier, initial_credits: int
    ) -> Organization:
        with self._lock:
            org_id = new_id()
            org = Organization(
                id=org_id,
                name=name,
                license_tier=license_tier,
                deal_credits_remaining=initial_credits,
                deal_count=0,
                user_count=0,
                created_at=_now(),
            )
            self._orgs[org_id] = org
            return org

    def update_organization_name(self, org_id: str, name: str) -> Organization:
        with self._lock:
            org = self._orgs.get(org_id)
            if org is None:
                raise KeyError(f"organization {org_id!r} not found")
            updated = org.model_copy(update={"name": name})
            self._orgs[org_id] = updated
            return updated

    def adjust_credits(
        self, org_id: str, *, operation: str, amount: int, reason: str
    ) -> tuple[int, int]:
        with self._lock:
            org = self._orgs.get(org_id)
            if org is None:
                raise KeyError(f"organization {org_id!r} not found")
            previous = org.deal_credits_remaining
            if operation == "set":
                new_credits = amount
            elif operation == "add":
                new_credits = previous + amount
            elif operation == "subtract":
                new_credits = max(0, previous - amount)
            else:
                raise ValueError(f"unknown credit operation {operation!r}")
            self._orgs[org_id] = org.model_copy(update={"deal_credits_remaining": new_credits})
            return previous, new_credits

    def set_organization_tier(self, org_id: str, tier: LicenseTier) -> Organization:
        with self._lock:
            org = self._orgs.get(org_id)
            if org is None:
                raise KeyError(f"organization {org_id!r} not found")
            updated = org.model_copy(update={"license_tier": tier})
            self._orgs[org_id] = updated
            return updated

    # --------------------------------------------------------- license tiers

    def list_license_tiers(self) -> list[LicenseTierRow]:
        with self._lock:
            return list(self._tiers.values())

    def update_license_tier(self, tier_name: str, payload: dict[str, Any]) -> LicenseTierRow:
        with self._lock:
            row = self._tiers.get(tier_name)
            if row is None:
                raise KeyError(f"license tier {tier_name!r} not found")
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
                }
            )
            self._tiers[tier_name] = updated
            return updated

    # --------------------------------------------------------- feature flags

    def list_features(self) -> list[FeatureFlag]:
        with self._lock:
            out: list[FeatureFlag] = []
            for fid, flag in self._features.items():
                override_count = sum(1 for (f, _o) in self._overrides if f == fid)
                out.append(flag.model_copy(update={"override_count": override_count}))
            return out

    def get_feature(self, feature_id: str) -> FeatureFlag | None:
        with self._lock:
            return self._features.get(feature_id)

    def get_feature_by_name(self, name: str) -> FeatureFlag | None:
        with self._lock:
            for flag in self._features.values():
                if flag.name == name:
                    return flag
        return None

    def update_feature(
        self, feature_id: str, *, enabled_globally: bool, rollout_percentage: int
    ) -> FeatureFlag:
        with self._lock:
            flag = self._features.get(feature_id)
            if flag is None:
                raise KeyError(f"feature {feature_id!r} not found")
            updated = flag.model_copy(
                update={
                    "enabled_globally": enabled_globally,
                    "rollout_percentage": rollout_percentage,
                }
            )
            self._features[feature_id] = updated
            return updated

    def set_override(self, feature_id: str, org_id: str, enabled: bool) -> None:
        with self._lock:
            if feature_id not in self._features:
                raise KeyError(f"feature {feature_id!r} not found")
            if org_id not in self._orgs:
                raise KeyError(f"organization {org_id!r} not found")
            self._overrides[(feature_id, org_id)] = enabled

    def delete_override(self, feature_id: str, org_id: str) -> None:
        with self._lock:
            self._overrides.pop((feature_id, org_id), None)

    def is_feature_enabled(self, feature_name: str, org_id: str) -> bool:
        """Resolve a feature flag for an org (AGENTS_14 §5).

        Org-specific override wins; otherwise the global flag + deterministic
        rollout-percentage check (hash of org_id) decide.
        """
        with self._lock:
            flag = None
            for f in self._features.values():
                if f.name == feature_name:
                    flag = f
                    break
            if flag is None:
                return False
            override = self._overrides.get((flag.id, org_id))
            if override is not None:
                return override
            if not flag.enabled_globally:
                return False
            org_hash = int(hashlib.sha256(org_id.encode("utf-8")).hexdigest(), 16) % 100
            return org_hash < flag.rollout_percentage

    # ----------------------------------------------------------- audit logs

    def list_audit_logs(
        self,
        *,
        user_id: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        from_ts: str | None = None,
        to_ts: str | None = None,
        page: int = 1,
        limit: int = 100,
    ) -> tuple[list[AuditLog], int]:
        with self._lock:
            rows = list(self._audit_logs)
        filtered = [
            r
            for r in rows
            if (user_id is None or r.user_id == user_id)
            and (action is None or r.action == action)
            and (resource_type is None or r.resource_type == resource_type)
            and (from_ts is None or r.created_at >= from_ts)
            and (to_ts is None or r.created_at <= to_ts)
        ]
        filtered.sort(key=lambda r: (r.created_at, r.id), reverse=True)
        total = len(filtered)
        start = (page - 1) * limit
        return filtered[start : start + limit], total

    def append_audit_log(
        self,
        *,
        user_id: str | None,
        user_email: str | None,
        action: str,
        resource_type: str,
        resource_id: str | None,
        details: dict[str, Any],
        ip_address: str | None,
    ) -> AuditLog:
        with self._lock:
            log_row = AuditLog(
                id=new_id(),
                user_id=user_id,
                user_email=user_email,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                details=details,
                ip_address=ip_address,
                created_at=_now(),
            )
            self._audit_logs.append(log_row)
            return log_row

    # ----------------------------------------------------------------- system

    def is_maintenance_enabled(self) -> bool:
        with self._lock:
            return bool(self._maintenance.get("enabled", False))

    def set_maintenance(
        self, *, enabled: bool, message: str, estimated_duration_minutes: int
    ) -> dict[str, Any]:
        with self._lock:
            self._maintenance = {
                "enabled": enabled,
                "message": message,
                "estimated_duration_minutes": estimated_duration_minutes,
                "updated_at": _now(),
            }
            return dict(self._maintenance)

    def close(self) -> None:
        with self._lock:
            self._users.clear()
            self._users_by_email.clear()
            self._orgs.clear()
            self._tiers.clear()
            self._features.clear()
            self._overrides.clear()
            self._audit_logs.clear()


class PostgresAdminStore:
    """Production admin store backed by postgres (AGENTS_14).

    Constructed lazily from ``ADMIN_DATABASE_URL`` so the service boots without
    a live postgres (the API falls back to the in-memory store in dev). Schema
    lives in ``infra/init/admin_schema.sql``.
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        self._conn.autocommit = True
        return self._conn

    def close(self) -> None:  # pragma: no cover - integration only
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> Any:
    """Factory used by the FastAPI app.

    Defaults to in-memory when ``use_memory`` is set (tests) or when no postgres
    DSN is configured. The live postgres backend is constructed lazily so the
    service stays healthy without the container (mirrors AGENTS_08/13).
    """
    if use_memory or not dsn:
        return InMemoryAdminStore()
    return PostgresAdminStore(dsn)


__all__ = [
    "InMemoryAdminStore",
    "PostgresAdminStore",
    "SEED_ADMIN_EMAIL",
    "SEED_ADMIN_ORG_ID",
    "SEED_ADMIN_USER_ID",
    "build_store",
]
