"""Feature flag service (AGENTS_14 §2.3 + §5).

Wraps the store with audit emission: a global toggle + a per-org override each
emit a local ``audit_logs`` row + an AGENTS_08 ``AuditEvent``. Also exposes
the AGENTS_14 §5 ``is_feature_enabled`` resolution (org override wins;
otherwise global flag + deterministic rollout-percentage check).
"""

from __future__ import annotations

from fany_admin.auth import AdminPrincipal
from fany_admin.models import FeatureFlag
from fany_admin.services.audit_emitter import AuditEventSink, emit_audit
from fany_admin.storage import AdminStore


class FeatureService:
    """Toggle features globally + per-org (AGENTS_14 §2.3 + §5)."""

    def __init__(self, store: AdminStore, sink: AuditEventSink) -> None:
        self._store = store
        self._sink = sink

    def list(self) -> list[FeatureFlag]:
        return self._store.list_features()

    def update(
        self,
        principal: AdminPrincipal,
        feature_id: str,
        *,
        enabled_globally: bool,
        rollout_percentage: int,
    ) -> FeatureFlag:
        flag = self._store.update_feature(
            feature_id,
            enabled_globally=enabled_globally,
            rollout_percentage=rollout_percentage,
        )
        action = "feature.enabled" if enabled_globally else "feature.disabled"
        emit_audit(
            self._store,
            self._sink,
            action=action,
            resource_type="feature",
            resource_id=feature_id,
            details={
                "name": flag.name,
                "enabled_globally": enabled_globally,
                "rollout_percentage": rollout_percentage,
            },
            principal=principal,
        )
        return flag

    def set_override(
        self,
        principal: AdminPrincipal,
        feature_id: str,
        org_id: str,
        enabled: bool,
    ) -> None:
        self._store.set_override(feature_id, org_id, enabled)
        emit_audit(
            self._store,
            self._sink,
            action="feature.override_set",
            resource_type="feature",
            resource_id=feature_id,
            details={"organization_id": org_id, "enabled": enabled},
            principal=principal,
        )

    def delete_override(
        self,
        principal: AdminPrincipal,
        feature_id: str,
        org_id: str,
    ) -> None:
        self._store.delete_override(feature_id, org_id)
        emit_audit(
            self._store,
            self._sink,
            action="feature.override_deleted",
            resource_type="feature",
            resource_id=feature_id,
            details={"organization_id": org_id},
            principal=principal,
        )

    def is_enabled(self, feature_name: str, org_id: str) -> bool:
        return self._store.is_feature_enabled(feature_name, org_id)


__all__ = ["FeatureService"]
