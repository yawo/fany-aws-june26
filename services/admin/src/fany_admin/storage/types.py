"""Admin store protocol (AGENTS_14).

The store owns the ``users``, ``organizations``, ``license_tiers``,
``audit_logs``, ``feature_flags`` and ``feature_flag_overrides`` tables. It is
the persistence layer behind every ``/admin/*`` route.

Hermetic by default: the in-memory backend seeds the documented feature flags
+ license tiers so the admin service is fully functional without a live
postgres (mirrors AGENTS_08/13). The postgres backend is constructed lazily so
the service boots without the container.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from fany_admin.models import (
    AuditLog,
    FeatureFlag,
    LicenseTier,
    LicenseTierRow,
    Organization,
    Role,
    User,
)


@runtime_checkable
class AdminStore(Protocol):
    """Persistence for users / organizations / features / audit logs."""

    # --- users -----------------------------------------------------------
    def list_users(
        self,
        *,
        page: int = 1,
        limit: int = 50,
        role: str | None = None,
        status: str | None = None,
        org_id: str | None = None,
    ) -> tuple[list[User], int]: ...

    def get_user(self, user_id: str) -> User | None: ...

    def invite_user(
        self,
        *,
        email: str,
        name: str,
        role: Role,
        organization_id: str,
    ) -> User: ...

    def set_user_role(self, user_id: str, role: Role) -> User: ...

    def set_user_status(self, user_id: str, status: str) -> User: ...

    def bulk_deactivate(self, user_ids: list[str]) -> int: ...

    # --- organizations ---------------------------------------------------
    def list_organizations(
        self,
        *,
        page: int = 1,
        limit: int = 50,
        tier: str | None = None,
    ) -> tuple[list[Organization], int]: ...

    def get_organization(self, org_id: str) -> Organization | None: ...

    def create_organization(
        self, *, name: str, license_tier: LicenseTier, initial_credits: int
    ) -> Organization: ...

    def update_organization_name(self, org_id: str, name: str) -> Organization: ...

    def adjust_credits(
        self, org_id: str, *, operation: str, amount: int, reason: str
    ) -> tuple[int, int]: ...

    def set_organization_tier(self, org_id: str, tier: LicenseTier) -> Organization: ...

    # --- license tiers ---------------------------------------------------
    def list_license_tiers(self) -> list[LicenseTierRow]: ...

    def update_license_tier(self, tier_name: str, payload: dict[str, Any]) -> LicenseTierRow: ...

    # --- feature flags ---------------------------------------------------
    def list_features(self) -> list[FeatureFlag]: ...

    def get_feature(self, feature_id: str) -> FeatureFlag | None: ...

    def get_feature_by_name(self, name: str) -> FeatureFlag | None: ...

    def update_feature(
        self, feature_id: str, *, enabled_globally: bool, rollout_percentage: int
    ) -> FeatureFlag: ...

    def set_override(self, feature_id: str, org_id: str, enabled: bool) -> None: ...

    def delete_override(self, feature_id: str, org_id: str) -> None: ...

    def is_feature_enabled(self, feature_name: str, org_id: str) -> bool: ...

    # --- audit logs ------------------------------------------------------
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
    ) -> tuple[list[AuditLog], int]: ...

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
    ) -> AuditLog: ...

    # --- system ----------------------------------------------------------
    def is_maintenance_enabled(self) -> bool: ...

    def set_maintenance(
        self, *, enabled: bool, message: str, estimated_duration_minutes: int
    ) -> dict[str, Any]: ...

    def close(self) -> None: ...


__all__ = ["AdminStore"]
