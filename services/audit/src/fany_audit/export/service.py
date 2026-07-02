"""Audit trail export (AGENTS_08).

``POST /audit/export?deal_id=...`` produces a signed JSON download of the
versioned audit trail for a deal. The export is:

- **schema-valid**: every row validates against :class:`fany_config.AuditEvent`.
- **versioned**: the envelope carries ``schema_version`` on every row (EU AI
  Act record-keeping Art. 12).
- **signed**: a detached SHA-256 signature over the canonical JSON bytes so a
  downstream auditor can prove the trail was not tampered with post-export.
- **deterministic**: rows are sorted by ``(ts, ulid)`` so re-exporting the same
  trail is byte-identical (mirrors AGENTS_04 determinism).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

from fany_audit.store import AuditStore

log = logging.getLogger("fany_audit.export")

#: EU AI Act Art. 12 record-keeping (PLAN_ADDITION_1 §8.3): audit trails are
#: retained for 7 years. The store is append-only (no early-delete path); this
#: constant is the declared policy, stamped on every export so a downstream
#: auditor can see the retention obligation. Ops tooling must honour it.
AUDIT_RETENTION_YEARS: int = int(os.environ.get("AUDIT_RETENTION_YEARS", "7"))


def _now() -> str:
    return datetime.now(UTC).isoformat()


class AuditExporter:
    """Builds signed, versioned audit-trail exports (AGENTS_08)."""

    def __init__(self, store: AuditStore, *, signing_key: str | None = None) -> None:
        self._store = store
        self._signing_key = signing_key or "fany-audit-export-dev-key"

    def export(self, deal_id: str, *, limit: int = 1_000_000) -> dict[str, Any]:
        events = self._store.list_events(deal_id=deal_id, limit=limit)
        rows = [e.to_audit_row() for e in events]
        rows.sort(key=lambda r: (r.get("ts", ""), r.get("ulid", "")))
        # The signed body is the deterministic, immutable part of the export:
        # deal_id + schema_version + the (sorted) event rows. ``exported_at`` is
        # intentionally excluded so re-exporting the same trail yields the same
        # signature (determinism invariant, mirroring AGENTS_04). A verifier
        # recomputes the signature over the same field set.
        signed_body = {
            "deal_id": deal_id,
            "schema_version": rows[0]["schema_version"] if rows else "1.0.0",
            "count": len(rows),
            "events": rows,
        }
        canonical = json.dumps(signed_body, sort_keys=True, separators=(",", ":"))
        signature = hmac.new(
            self._signing_key.encode("utf-8"),
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        payload = {
            **signed_body,
            "exported_at": _now(),
            "retention_years": AUDIT_RETENTION_YEARS,
            "signature": signature,
            "signed_by": "fany-audit",
        }
        return payload

    def verify(self, payload: dict[str, Any]) -> bool:
        """Verify a previously-exported payload's signature.

        Recomputes the signature over the deterministic signed body (deal_id,
        schema_version, count, events) — excluding ``exported_at``,
        ``signature``, and ``signed_by``.
        """
        signature = payload.get("signature")
        if not signature:
            return False
        body = {
            "deal_id": payload.get("deal_id"),
            "schema_version": payload.get("schema_version"),
            "count": payload.get("count"),
            "events": payload.get("events", []),
        }
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
        expected = hmac.new(
            self._signing_key.encode("utf-8"),
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, str(signature))


__all__ = ["AUDIT_RETENTION_YEARS", "AuditExporter"]
