"""TOTP MFA service (AGENTS_16 §2.7).

Generates TOTP secrets + QR URLs, verifies 6-digit codes, and mints backup
codes. The secret is encrypted at rest via the :mod:`fany_auth.services.crypto`
envelope (AES-256-GCM, AGENTS_16 §5); backup codes are bcrypt-hashed before
storage and returned as plaintext exactly once (AGENTS_16 §5).

Hermetic: ``pyotp`` is the TOTP implementation (RFC 6238); the issuer is the
configured service name so authenticator apps label the entry correctly.
"""

from __future__ import annotations

import secrets

import pyotp

#: The label authenticator apps show for the entry (AGENTS_16 §2.7).
ISSUER = "Fany"

#: How many backup codes to mint on enable / regenerate (AGENTS_16 §2.5).
BACKUP_CODE_COUNT = 8


class TotpService:
    """Generate + verify TOTP secrets, QR URLs, and backup codes (§2.7)."""

    def __init__(self, *, issuer: str = ISSUER) -> None:
        self._issuer = issuer

    def generate_secret(self) -> str:
        return pyotp.random_base32()

    def provisioning_uri(self, *, email: str, secret: str) -> str:
        totp = pyotp.TOTP(secret)
        return totp.provisioning_uri(name=email, issuer_name=self._issuer)

    def verify(self, *, secret: str, code: str) -> bool:
        totp = pyotp.TOTP(secret)
        return totp.verify(code, valid_window=1)

    def generate_backup_codes(self, count: int = BACKUP_CODE_COUNT) -> list[str]:
        return [secrets.token_hex(4).upper() for _ in range(count)]


__all__ = ["ISSUER", "TotpService"]
