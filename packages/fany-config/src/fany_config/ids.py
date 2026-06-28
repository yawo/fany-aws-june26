"""Canonical id helpers.

Every financial entity, document, adjustment, flag, and rule uses a ULID
string. No service invents its own id scheme (PLAN §2.2).
"""

from __future__ import annotations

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
