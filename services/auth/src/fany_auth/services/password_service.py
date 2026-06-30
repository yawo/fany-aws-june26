"""Password hashing + verification (AGENTS_15 §3).

Uses Argon2id (``argon2-cffi``) — already a transitive dependency of the
workspace (via minio's cryptography chain) and the modern OWASP-recommended
hash. The hash string is stored verbatim in ``users.password_hash``; a
``None`` hash means the user authenticates via an OAuth provider only.
"""

from __future__ import annotations

import hashlib
import logging
import re
import urllib.request

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

log = logging.getLogger("fany_auth.password")

#: S3: complexity regex — at least one lower, one upper, one digit, one special.
_COMPLEXITY_RE = re.compile(
    r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^a-zA-Z0-9]).+$"
)


def validate_strength(password: str) -> None:
    """Reject weak or breached passwords (S3).

    Raises ``ValueError`` with a descriptive message on failure.
    """
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    if not _COMPLEXITY_RE.match(password):
        raise ValueError(
            "password must contain uppercase, lowercase, digit, and special character"
        )
    # ponytail: HaveIBeenPwned k-anonymity check — best-effort, never blocks on failure
    _hibp_check(password)


def _hibp_check(password: str) -> None:
    """Query HaveIBeenPwned with k-anonymity (SHA-1 prefix)."""
    sha1 = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    prefix, suffix = sha1[:5], sha1[5:]
    try:
        url = f"https://api.pwnedpasswords.com/range/{prefix}"
        req = urllib.request.Request(url, headers={"User-Agent": "fany-auth/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            body = resp.read().decode("utf-8")
        for line in body.splitlines():
            if line.split(":")[0] == suffix:
                raise ValueError("password has appeared in a data breach")
    except ValueError:
        raise  # re-raise our own ValueError
    except Exception:
        pass  # ponytail: network failure is non-blocking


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


__all__ = ["PasswordService", "validate_strength"]
