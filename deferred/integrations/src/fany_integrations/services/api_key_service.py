"""API key generation + validation (AGENTS_18 §2.6).

The service is the single seam the route layer + the API key middleware talk
to. Keys are generated with a ``fany_`` prefix + a 32-byte random token, then
hashed (SHA-256 + salt) before storage. The full key is returned **once** on
creation (mirrors the AGENTS_18 §6 success criterion: "API key creation returns
full key once"). Validation hashes the supplied key and looks it up by hash so
the stored key is never compared in plaintext.

Hermetic by default: the in-memory store is the only backend needed for
tests; the postgres backend is constructed lazily (mirrors AGENTS_16/17).
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import UTC, datetime
from typing import Any

from fany_integrations.errors import IntegrationsError
from fany_integrations.models import API_KEY_SCOPES, APIKey
from fany_integrations.settings import IntegrationsSettings
from fany_integrations.storage import IntegrationsStore

log = logging.getLogger("fany_integrations.api_key")


#: Prefix every issued API key carries (AGENTS_18 §2.3 + §6).
KEY_PREFIX_NAMESPACE = "fany_"
#: Length of the random portion of the key (bytes -> hex = 64 chars).
KEY_RANDOM_BYTES = 32
#: Length of the stored key prefix (used to identify a key without revealing it).
STORED_PREFIX_LENGTH = 8


def _now() -> str:
    return datetime.now(UTC).isoformat()


class APIKeyService:
    """Generate, validate, and log API key usage (AGENTS_18 §2.6)."""

    def __init__(
        self,
        store: IntegrationsStore,
        *,
        settings: IntegrationsSettings | None = None,
    ) -> None:
        self._store = store
        self._settings = settings or IntegrationsSettings()

    @property
    def store(self) -> IntegrationsStore:
        return self._store

    def _hash_key(self, raw_key: str) -> str:
        """Hash a raw API key with the configured salt (SHA-256)."""
        salt = self._settings.api_key_salt
        return hashlib.sha256(f"{salt}:{raw_key}".encode()).hexdigest()

    def create_key(
        self,
        *,
        user_id: str,
        name: str,
        scopes: list[str],
        expires_at: str | None,
    ) -> tuple[APIKey, str]:
        """Generate a new API key. Returns the stored row + the full key once."""
        self._validate_scopes(scopes)
        raw_key = self._generate_raw_key()
        key_hash = self._hash_key(raw_key)
        key_prefix = raw_key[:STORED_PREFIX_LENGTH]
        api_key = self._store.create_api_key(
            user_id=user_id,
            name=name,
            key_hash=key_hash,
            key_prefix=key_prefix,
            scopes=list(scopes),
            expires_at=expires_at,
        )
        return api_key, raw_key

    def _generate_raw_key(self) -> str:
        """Generate a fresh ``fany_<hex>`` API key."""
        random_hex = secrets.token_hex(KEY_RANDOM_BYTES)
        return f"{KEY_PREFIX_NAMESPACE}{random_hex}"

    def _validate_scopes(self, scopes: list[str]) -> None:
        for scope in scopes:
            if scope not in API_KEY_SCOPES:
                raise IntegrationsError(
                    f"unknown scope {scope!r}; allowed: {', '.join(API_KEY_SCOPES)}",
                    status=400,
                )

    def validate(self, raw_key: str) -> APIKey | None:
        """Validate a raw API key. Returns the key row on success, ``None`` otherwise.

        Checks: prefix shape, hash lookup, enabled, not expired. Updates
        ``last_used_at`` on success.
        """
        if not raw_key.startswith(KEY_PREFIX_NAMESPACE):
            return None
        key_hash = self._hash_key(raw_key)
        api_key = self._store.find_api_key_by_hash(key_hash)
        if api_key is None:
            return None
        if not api_key.enabled:
            return None
        if api_key.expires_at is not None and api_key.expires_at < _now():
            return None
        self._store.touch_api_key_last_used(api_key.id, _now())
        return api_key

    def has_scope(self, api_key: APIKey, required_scope: str) -> bool:
        """Check that ``api_key`` carries ``required_scope``."""
        return required_scope in api_key.scopes

    def log_usage(
        self,
        *,
        api_key_id: str,
        endpoint: str,
        method: str,
        status_code: int,
        response_time_ms: int | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        """Record an API key usage row (AGENTS_18 §2.6)."""
        self._store.log_api_key_usage(
            api_key_id=api_key_id,
            endpoint=endpoint,
            method=method,
            status_code=status_code,
            response_time_ms=response_time_ms,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    def usage_summary(
        self,
        api_key_id: str,
        *,
        from_ts: str | None = None,
        to_ts: str | None = None,
    ) -> dict[str, Any]:
        """Build the ``summary`` payload for ``GET /settings/api-keys/{id}/usage``."""
        records = self._store.list_api_key_usage(api_key_id, from_ts=from_ts, to_ts=to_ts)
        by_endpoint: dict[str, int] = {}
        for record in records:
            by_endpoint[record.endpoint] = by_endpoint.get(record.endpoint, 0) + 1
        return {
            "total_requests": len(records),
            "by_endpoint": by_endpoint,
        }


__all__ = [
    "APIKeyService",
    "KEY_PREFIX_NAMESPACE",
    "STORED_PREFIX_LENGTH",
]
