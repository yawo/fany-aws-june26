"""Billing service FastAPI app (AGENTS_16 §2.1)."""

from fany_billing.api.app import app, create_app

__all__ = ["app", "create_app"]
