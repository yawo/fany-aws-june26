"""Cloud-agnostic storage abstraction.

The ``Storage`` protocol is the single interface every service uses to read and
write document blobs. The MinIO/S3 implementation lives in the ingestion
service; this module only owns the contract so shared packages stay free of
any object-store SDK (PRD: cloud-agnostic, no AWS-specific SDKs in shared
packages).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Storage(Protocol):
    """Minimal object-storage contract used by ingestion and later services."""

    def put(self, key: str, data: bytes, *, content_type: str | None = None) -> str:
        """Store ``data`` under ``key``; return the storage key."""
        ...

    def get(self, key: str) -> bytes:
        """Return the raw bytes stored under ``key``."""
        ...

    def delete(self, key: str) -> None:
        """Delete ``key`` from the store (GDPR right-to-erasure + deal offboarding)."""
        ...

    def exists(self, key: str) -> bool:
        """Return True if ``key`` is present in the store."""
        ...

    def presigned_get(self, key: str, expires_seconds: int = 900) -> str:
        """Return a URL/signed string that retrieves ``key`` for a limited time."""
        ...
