"""JWT claim models (AGENTS_15 §2.4)."""

from __future__ import annotations

from typing import TypedDict


class TokenSubject(TypedDict):
    """The principal the JWT identifies (mirrors §2.4 access-token claims)."""

    sub: str
    email: str
    role: str
    org_id: str | None
    permissions: list[str]


class Claims(TypedDict):
    """Access-token claim set (AGENTS_15 §2.4)."""

    sub: str
    email: str
    role: str
    org_id: str | None
    permissions: list[str]
    iat: int
    exp: int


__all__ = ["Claims", "TokenSubject"]
