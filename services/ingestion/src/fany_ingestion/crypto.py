"""AES-256-GCM client-side encryption for document blobs.

The ingestion service encrypts every original + extracted payload before it
hits object storage, so MinIO only ever sees ciphertext (PRD: client-side
encryption before blob upload). Key material comes from env via the
``SecretProvider`` abstraction; v1 dev reads ``DOCUMENT_ENCRYPTION_KEY``.

Wire format (envelope):
    version(5) || key_id_len(1) || key_id || nonce(12) || ciphertext
"""

from __future__ import annotations

import hashlib
import hmac
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_VERSION = b"FANY1"
_NONCE_LEN = 12


def _derive_key(raw: str) -> bytes:
    """Derive a 32-byte AES key from configured key material.

    We normalise through SHA-256 so any sufficiently long secret yields a valid
    AES-256 key, regardless of whether it was provided raw or base64-encoded.
    """
    return hashlib.sha256(raw.encode("utf-8")).digest()


def seal(plaintext: bytes, key_material: str, *, key_id: str = "default") -> bytes:
    """Encrypt ``plaintext`` with AES-256-GCM, returning the wire envelope."""
    nonce = os.urandom(_NONCE_LEN)
    ct = AESGCM(_derive_key(key_material)).encrypt(nonce, plaintext, None)
    kid = key_id.encode("utf-8")
    return _VERSION + bytes([len(kid)]) + kid + nonce + ct


def open_blob(sealed: bytes, key_material: str) -> bytes:
    """Decrypt a sealed envelope produced by :func:`seal`."""
    if not sealed.startswith(_VERSION):
        raise ValueError("unknown ciphertext envelope version")
    rest = sealed[len(_VERSION) :]
    (kid_len,) = rest[:1]
    rest = rest[1:]
    rest = rest[kid_len:]  # drop key id (used for key selection by callers)
    nonce = rest[:_NONCE_LEN]
    ct = rest[_NONCE_LEN:]
    return AESGCM(_derive_key(key_material)).decrypt(nonce, ct, None)


def sha256_hex(data: bytes) -> str:
    """Hex sha256 of ``data`` (idempotency key)."""
    return hashlib.sha256(data).hexdigest()


def constant_time_eq(a: bytes, b: bytes) -> bool:
    """Constant-time byte comparison."""
    return hmac.compare_digest(a, b)


def key_id_for(raw_key: str) -> str:
    """Stable, non-secret id for a key (first 8 hex of its digest)."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:8]
