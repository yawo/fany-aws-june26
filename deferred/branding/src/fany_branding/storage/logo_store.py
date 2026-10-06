"""Logo object-storage abstraction (AGENTS_19 §2.3 + §4).

Logos are stored as brand assets (``brand_assets`` row + object-storage blob).
The store interface is the single seam the branding routes talk to; the
hermetic :class:`InMemoryLogoStore` keeps the bytes in-process so tests +
dev boot without MinIO. The production :class:`MinioLogoStore` is constructed
lazily so the service boots without the container (mirrors the AGENTS_18
provider lazy-client pattern).

Logo URLs are opaque, signed-style paths the portal BFF proxies back to the
branding service (``/branding/assets/{asset_id}``); the browser never sees a
MinIO URL directly (mirrors the AGENTS_10 BFF posture).
"""

from __future__ import annotations

import logging
from typing import Any, Protocol, runtime_checkable

log = logging.getLogger("fany_branding.logo_store")


@runtime_checkable
class LogoStore(Protocol):
    """Object-storage seam for brand logos (AGENTS_19 §2.3)."""

    def put(
        self,
        *,
        storage_key: str,
        content_type: str,
        data: bytes,
    ) -> str:
        """Store the bytes; return the public-ish URL the portal can proxy."""

    def get(self, storage_key: str) -> tuple[bytes, str] | None:
        """Return ``(data, content_type)`` for the key, or ``None`` if absent."""

    def delete(self, storage_key: str) -> bool:
        """Remove the stored bytes; return whether a row was deleted."""


class InMemoryLogoStore:
    """Hermetic logo store: bytes live in-process (tests + dev).

    Returns a synthetic URL of the form ``/branding/assets/<key>`` so the
    branding service can serve the bytes back over its own route (the portal
    BFF proxies that path to the browser).
    """

    def __init__(self) -> None:
        self._blobs: dict[str, tuple[bytes, str]] = {}

    def put(
        self,
        *,
        storage_key: str,
        content_type: str,
        data: bytes,
    ) -> str:
        self._blobs[storage_key] = (data, content_type)
        return f"/branding/assets/{storage_key}"

    def get(self, storage_key: str) -> tuple[bytes, str] | None:
        return self._blobs.get(storage_key)

    def delete(self, storage_key: str) -> bool:
        return self._blobs.pop(storage_key, None) is not None


class MinioLogoStore:  # pragma: no cover - integration only
    """Production logo store backed by MinIO (AGENTS_19 §4).

    Constructed lazily from ``BRANDING_ASSETS_STORAGE`` so the service boots
    without the container. The bucket is created on first connect if missing.
    """

    def __init__(self, bucket: str, *, endpoint: str | None = None) -> None:
        self._bucket = bucket
        self._endpoint = endpoint
        self._client: Any = None

    def _connect(self) -> Any:
        if self._client is not None:
            return self._client
        import os

        from minio import Minio

        endpoint = self._endpoint or os.environ.get("MINIO_ENDPOINT", "minio:9000") or "minio:9000"
        access_key = os.environ.get("MINIO_ROOT_USER", "fany")
        secret_key = os.environ.get("MINIO_ROOT_PASSWORD", "fany_dev_password")
        secure = endpoint.startswith("https://")
        endpoint_clean = endpoint.removeprefix("https://").removeprefix("http://")
        client = Minio(endpoint_clean, access_key=access_key, secret_key=secret_key, secure=secure)
        if not client.bucket_exists(self._bucket):
            client.make_bucket(self._bucket)
        self._client = client
        return client

    def put(
        self,
        *,
        storage_key: str,
        content_type: str,
        data: bytes,
    ) -> str:
        from io import BytesIO

        client = self._connect()
        client.put_object(
            self._bucket,
            storage_key,
            BytesIO(data),
            length=len(data),
            content_type=content_type,
        )
        return f"/branding/assets/{storage_key}"

    def get(self, storage_key: str) -> tuple[bytes, str] | None:
        try:
            client = self._connect()
            response = client.get_object(self._bucket, storage_key)
            try:
                data = response.read()
                content_type = response.headers.get("Content-Type", "application/octet-stream")
                return data, content_type
            finally:
                response.close()
                response.release_conn()
        except Exception as exc:
            log.warning("logo get %s failed: %s", storage_key, exc)
            return None

    def delete(self, storage_key: str) -> bool:
        try:
            client = self._connect()
            client.remove_object(self._bucket, storage_key)
            return True
        except Exception as exc:
            log.warning("logo delete %s failed: %s", storage_key, exc)
            return False


def build_logo_store(storage_url: str | None = None) -> LogoStore:
    """Factory used by the FastAPI app.

    ``s3://fany-brand-assets`` (or any ``s3://`` URL) selects the MinIO backend;
    anything else (empty, ``memory://``) selects the hermetic in-memory store.
    """
    if storage_url and storage_url.startswith("s3://"):
        bucket = storage_url.removeprefix("s3://").split("/", 1)[0] or "fany-brand-assets"
        return MinioLogoStore(bucket)
    return InMemoryLogoStore()


__all__ = [
    "InMemoryLogoStore",
    "LogoStore",
    "MinioLogoStore",
    "build_logo_store",
]
