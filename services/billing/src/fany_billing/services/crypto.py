"""AES-256-GCM envelope for billing secrets at rest (AGENTS_16 §5).

AGENTS_16 §5 lists the encryption at rest requirements: MFA secrets, SSO
config (SAML certs + OIDC secrets), and any billing-side secrets. The
envelope is a compact ``v1.<nonce>.<ct>`` string so the stored value stays a
single TEXT column (mirrors the AGENTS_15 password-hash storage shape).

Hermetic: derives the key from the configured encryption key (PBKDF2-HMAC-SHA256,
100k iterations) so any 32-byte-or-longer passphrase works; production pins
``BILLING_ENCRYPTION_KEY`` to a 32-byte hex key.
"""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

#: Envelope version; bumped only on a breaking change to the format.
_VERSION = "v1"
_NONCE_BYTES = 12
_KDF_ITERS = 100_000


def _derive_key(passphrase: str) -> bytes:
    """Derive a 32-byte AES key from a passphrase (PBKDF2-HMAC-SHA256).

    A fixed salt is deliberate: the threat model is at-rest confidentiality
    given a leaked DB dump + a separately-stored key. The passphrase is the
    secret; the salt is not. Production rotates the passphrase (re-encrypt) to
    change the effective key.
    """
    return hashlib.pbkdf2_hmac(
        "sha256",
        passphrase.encode("utf-8"),
        b"fany-billing-salt",
        _KDF_ITERS,
        dklen=32,
    )


def encrypt(plaintext: str, *, key: str | None = None) -> str:
    """Encrypt ``plaintext`` to a ``v1.<nonce>.<ct>`` envelope string."""
    from fany_billing.settings import DEFAULT_BILLING_ENCRYPTION_KEY

    secret = key or DEFAULT_BILLING_ENCRYPTION_KEY
    aes = AESGCM(_derive_key(secret))
    nonce = os.urandom(_NONCE_BYTES)
    ct = aes.encrypt(nonce, plaintext.encode("utf-8"), None)
    return f"{_VERSION}.{base64.b64encode(nonce).decode()}.{base64.b64encode(ct).decode()}"


def decrypt(envelope: str, *, key: str | None = None) -> str:
    """Decrypt a ``v1.<nonce>.<ct>`` envelope; raise ``ValueError`` on failure."""
    from fany_billing.settings import DEFAULT_BILLING_ENCRYPTION_KEY

    if not envelope or not envelope.startswith(f"{_VERSION}."):
        raise ValueError("not an encrypted envelope")
    _, nonce_b64, ct_b64 = envelope.split(".", 2)
    secret = key or DEFAULT_BILLING_ENCRYPTION_KEY
    aes = AESGCM(_derive_key(secret))
    try:
        nonce = base64.b64decode(nonce_b64)
        ct = base64.b64decode(ct_b64)
        return aes.decrypt(nonce, ct, None).decode("utf-8")
    except Exception as exc:
        raise ValueError("decryption failed") from exc


__all__ = ["decrypt", "encrypt"]
