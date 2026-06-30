"""Shared service-layer errors (AGENTS_18).

Kept in a separate module so the service layer + route layer can both depend
on :class:`IntegrationsError` without a circular import (the route layer
imports the error, the service layer raises it).
"""

from __future__ import annotations


class IntegrationsError(Exception):
    """Base integrations error (routes map these to 4xx)."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


__all__ = ["IntegrationsError"]
