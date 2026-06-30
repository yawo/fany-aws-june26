"""Integrations service API app re-exported at ``fany_integrations.api``."""

from __future__ import annotations

from fany_integrations.api.app import app, create_app

__all__ = ["app", "create_app"]
