"""Password hashing + verification (AGENTS_15 §3).

Uses Argon2id (``argon2-cffi``) — already a transitive dependency of the
workspace (via minio's cryptography chain) and the modern OWASP-recommended
hash. The hash string is stored verbatim in ``users.password_hash``; a
``None`` hash means the user authenticates via an OAuth provider only.
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError


class PasswordService:
    """Hash + verify passwords (Argon2id)."""

    def __init__(self, hasher: PasswordHasher | None = None) -> None:
        self._hasher = hasher or PasswordHasher()

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str | None, password: str) -> bool:
        if not password_hash:
            return False
        try:
            self._hasher.verify(password_hash, password)
            return True
        except VerifyMismatchError:
            return False
        except Exception:
            return False

    def needs_rehash(self, password_hash: str | None) -> bool:
        """Whether a stored hash should be re-hashed (params drifted)."""
        if not password_hash:
            return False
        return self._hasher.check_needs_rehash(password_hash)


__all__ = ["PasswordService"]
