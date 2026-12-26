"""Canonical id helpers.

Every financial entity, document, adjustment, flag, and rule uses a ULID
string. No service invents its own id scheme (PLAN §2.2).
"""

from __future__ import annotations

import hashlib
from typing import Annotated

from pydantic import StringConstraints

# ULID = 26 char Crockford base32 string. We keep it as a plain str alias so it
# is JSON-serialisable and drop-in wherever a string id is expected, while
# still being a distinct type for type-checking boundaries.
ULID = Annotated[
    str, StringConstraints(min_length=26, max_length=26, pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")
]


def new_id() -> str:
    """Return a fresh ULID string."""
    from ulid import ULID as _Ulid

    return str(_Ulid())


_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def deterministic_id(*parts: str) -> str:
    """Stable 26-char ULID-shaped ID from a documented deterministic key.

    Retry/resume of the same inputs yields the same stage/open-item/finding
    IDs, so replays never duplicate register records (DD plan M4.6/M6).
    Moved here from ``fany_agents.diligence.runner`` (which re-exports it)
    so ingestion can mint stable open-item IDs without importing agents.
    The derivation is unchanged: existing IDs stay stable.
    """
    digest = hashlib.sha256("\x1f".join(parts).encode()).digest()
    value = int.from_bytes(digest[:17], "big") >> 6  # 130 bits
    chars = []
    for _ in range(26):
        chars.append(_CROCKFORD[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


__all__ = ["ULID", "deterministic_id", "new_id"]
