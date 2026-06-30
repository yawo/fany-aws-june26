"""Backup-code hashing + verification (AGENTS_16 §5 + §2.7).

Backup codes are bcrypt-hashed before storage and returned as plaintext exactly
once (AGENTS_16 §5). Verification consumes the code (single-use) so a leaked
backup code cannot be replayed.
"""

from __future__ import annotations

import bcrypt

#: bcrypt cost factor for backup codes (lower than the OWASP-recommended 12
#: because backup codes are one-time + 8-char hex; the tradeoff is brute-force
#: resistance vs. login latency on the recovery path).
_COST = 12


def hash_backup_code(code: str) -> str:
    """Return a bcrypt hash of ``code`` (AGENTS_16 §5)."""
    salt = bcrypt.gensalt(rounds=_COST)
    return bcrypt.hashpw(code.encode("utf-8"), salt).decode("utf-8")


def verify_backup_code(code: str, hashed: str) -> bool:
    """Verify ``code`` against ``hashed`` (constant-time; AGENTS_16 §5)."""
    try:
        return bcrypt.checkpw(code.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


__all__ = ["hash_backup_code", "verify_backup_code"]
