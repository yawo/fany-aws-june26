"""Entrypoint module for the integrations service (AGENTS_18 §2.1).

The FastAPI app lives in :mod:`fany_integrations.api.app` (``create_app`` +
``app``). This module re-exports ``app`` so the documented entrypoint
``fany_integrations.main:app`` resolves, mirroring the AGENTS_18 §2.1 layout
(``main.py`` as the FastAPI app).
"""

from __future__ import annotations

from fany_integrations.api.app import app, create_app

__all__ = ["app", "create_app"]
