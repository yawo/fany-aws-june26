"""fany-dashboard: user dashboard aggregation service (AGENTS_12).

A pure aggregator: it fans out to ingestion (deals + documents + coverage),
agents (runs), audit (last-activity events), and output (one-page PDF URL) to
compose the dashboard widgets the portal SPA renders. It owns no database
state of its own (an optional Redis summary cache is the only side-effect).

Public surface:
    create_app                 — FastAPI app (GET /dashboard/*).
    DashboardService           — composes summary/pipeline/recent/usage.
    HttpDashboardClients       — default HTTP fan-out clients.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import FastAPI


from fany_dashboard.clients import (
    AgentsClientProtocol,
    AgentsRun,
    AuditClientProtocol,
    DealRow,
    EnvLicenseSource,
    HttpDashboardClients,
    IngestionClientProtocol,
    LicenseSource,
    OutputClientProtocol,
)
from fany_dashboard.service import DashboardService, PrincipalContext

__all__ = [
    "AgentsClientProtocol",
    "AgentsRun",
    "AuditClientProtocol",
    "DashboardService",
    "DealRow",
    "EnvLicenseSource",
    "HttpDashboardClients",
    "IngestionClientProtocol",
    "LicenseSource",
    "OutputClientProtocol",
    "PrincipalContext",
    "create_app",
]


def create_app(service: DashboardService | None = None) -> FastAPI:
    """Construct the dashboard FastAPI app (lazy import to keep package import cheap).

    ``service`` lets hermetic tests inject stubbed upstream clients (matching the
    api-level :func:`create_app` signature used by :mod:`fany_dashboard.api`).
    """
    from fany_dashboard.api import create_app as _create_app

    return _create_app(service=service)
