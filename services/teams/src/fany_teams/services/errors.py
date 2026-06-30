"""Shared service-layer errors (AGENTS_17 §2.6).

Kept in a separate module so :mod:`team_service` + :mod:`membership_service`
can both depend on ``TeamError`` without a circular import (both import the
error, neither imports the other at module load time).
"""

from __future__ import annotations


class TeamError(Exception):
    """Base teams error (routes map these to 4xx)."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


__all__ = ["TeamError"]
