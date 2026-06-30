"""Object storage backed by MinIO (S3-compatible).

Implements the ``fany_config.Storage`` protocol. The service stores ciphertext
blobs (see :mod:`fany_ingestion.crypto`); this layer is transport-only and never
sees plaintext.
"""

from __future__ import annotations

from io import BytesIO

from minio import Minio
from minio.error import S3Error


class MinIOStorage:
    """MinIO/S3 implementation of the ``Storage`` protocol."""

    def __init__(
        self, endpoint: str, access_key: str, secret_key: str, bucket: str, secure: bool = False
    ) -> None:
        self._bucket = bucket
        self._client = Minio(
            endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )
        self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        try:
            if not self._client.bucket_exists(self._bucket):
                self._client.make_bucket(self._bucket)
        except S3Error:
            # Tests construct storage against a non-running MinIO; defer hard
            # failures until first I/O so construction stays cheap.
            pass

    def put(self, key: str, data: bytes, *, content_type: str | None = None) -> str:
        self._client.put_object(
            self._bucket,
            key,
            BytesIO(data),
            length=len(data),
            content_type=content_type or "application/octet-stream",
        )
        return key

    def get(self, key: str) -> bytes:
        obj = self._client.get_object(self._bucket, key)
        try:
            return obj.read()
        finally:
            obj.close()
            obj.release_conn()

    def exists(self, key: str) -> bool:
        try:
            self._client.stat_object(self._bucket, key)
            return True
        except S3Error:
            return False

    def delete(self, key: str) -> None:
        try:
            self._client.remove_object(self._bucket, key)
        except S3Error:
            pass

    def presigned_get(self, key: str, expires_seconds: int = 900) -> str:
        from datetime import timedelta

        return self._client.presigned_get_object(
            self._bucket, key, expires=timedelta(seconds=expires_seconds)
        )


class InMemoryStorage:
    """Process-local storage used by tests when MinIO is unavailable."""

    def __init__(self) -> None:
        self._store: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, *, content_type: str | None = None) -> str:
        self._store[key] = data
        return key

    def get(self, key: str) -> bytes:
        return self._store[key]

    def exists(self, key: str) -> bool:
        return key in self._store

    def delete(self, key: str) -> None:
        self._store.pop(key, None)

    def presigned_get(self, key: str, expires_seconds: int = 900) -> str:
        return f"memory://{key}?expires={expires_seconds}"
