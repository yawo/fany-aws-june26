"""Organization management service (AGENTS_14 §2.3).

Wraps the store with audit emission: create / rename / credit-adjust /
tier-change each emit a local ``audit_logs`` row + an AGENTS_08 ``AuditEvent``.
"""

from __future__ import annotations

from fany_admin.auth import AdminPrincipal
from fany_admin.models import LicenseTier, Organization
from fany_admin.services.audit_emitter import AuditEventSink, emit_audit
from fany_admin.storage import AdminStore


class OrganizationService:
    """Create / adjust credits / tier change (AGENTS_14 §2.3)."""

    def __init__(self, store: AdminStore, sink: AuditEventSink) -> None:
        self._store = store
        self._sink = sink

    def list(
        self,
        *,
        page: int,
        limit: int,
        tier: str | None,
    ) -> tuple[list[Organization], int]:
        return self._store.list_organizations(page=page, limit=limit, tier=tier)

    def create(
        self,
        principal: AdminPrincipal,
        *,
        name: str,
        license_tier: LicenseTier,
        initial_credits: int,
    ) -> Organization:
        org = self._store.create_organization(
            name=name,
            license_tier=license_tier,
            initial_credits=initial_credits,
        )
        emit_audit(
            self._store,
            self._sink,
            action="organization.created",
            resource_type="organization",
            resource_id=org.id,
            details={
                "name": name,
                "license_tier": license_tier,
                "initial_credits": initial_credits,
            },
            principal=principal,
        )
        return org

    def rename(self, principal: AdminPrincipal, org_id: str, name: str) -> Organization:
        org = self._store.update_organization_name(org_id, name)
        emit_audit(
            self._store,
            self._sink,
            action="organization.renamed",
            resource_type="organization",
            resource_id=org_id,
            details={"name": name},
            principal=principal,
        )
        return org

    def adjust_credits(
        self,
        principal: AdminPrincipal,
        org_id: str,
        *,
        operation: str,
        amount: int,
        reason: str,
    ) -> tuple[int, int]:
        previous, new_credits = self._store.adjust_credits(
            org_id,
            operation=operation,
            amount=amount,
            reason=reason,
        )
        emit_audit(
            self._store,
            self._sink,
            action="organization.credits_adjusted",
            resource_type="organization",
            resource_id=org_id,
            details={
                "operation": operation,
                "amount": amount,
                "reason": reason,
                "previous_credits": previous,
                "new_credits": new_credits,
            },
            principal=principal,
        )
        return previous, new_credits

    def set_tier(self, principal: AdminPrincipal, org_id: str, tier: LicenseTier) -> Organization:
        before = self._store.get_organization(org_id)
        old_tier = before.license_tier if before else None
        org = self._store.set_organization_tier(org_id, tier)
        emit_audit(
            self._store,
            self._sink,
            action="organization.tier_changed",
            resource_type="organization",
            resource_id=org_id,
            details={"old_tier": old_tier, "new_tier": tier},
            principal=principal,
        )
        return org


__all__ = ["OrganizationService"]
