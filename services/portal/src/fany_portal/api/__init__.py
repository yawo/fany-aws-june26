"""BFF FastAPI app re-exported at ``fany_portal.api``.

The implementation lives in ``fany_portal.api.app`` (``create_app`` + ``app``);
this shim keeps ``from fany_portal.api import create_app`` working, mirroring
the other fany services.
"""

from __future__ import annotations

from fany_portal.api.app import app, create_app

__all__ = ["app", "create_app"]
