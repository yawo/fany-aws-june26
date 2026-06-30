"""fany-portal: BFF gateway for the client portal (AGENTS_10).

Thin auth-aware gateway that proxies browser calls to the internal services
(AGENTS_01/02/05/07/08/09). The browser only ever sees ``/bff/*`` paths and
short-lived bearer tokens; all upstream calls carry server-side scoping
headers (``X-Client-Id``/``X-Deal-Id``) derived from the authenticated
principal.

v1 auth: signed HMAC bearer tokens (see ``docs/portal_auth.md``); OIDC is the
documented production upgrade path.

Public surface:
    create_app — FastAPI app (BFF + health endpoints).
    PortalSettings — env-driven upstream base URLs + auth key.
    Principal / issue_token / verify_token — auth primitives.
    IngestionClient / GraphClient / AgentsClient / ModelsClient /
        AuditClient / OutputClient — injectable upstream clients.
"""

from __future__ import annotations

from fany_portal.api import create_app
from fany_portal.auth import (
    Principal,
    TokenError,
    issue_token,
    verify_token,
)
from fany_portal.clients import (
    AdminClient,
    AgentsClient,
    AuditClient,
    BillingClient,
    DashboardClient,
    GraphClient,
    IngestionClient,
    IntegrationsClient,
    ModelsClient,
    NotificationsClient,
    OutputClient,
    SettingsClient,
    TeamsClient,
)
from fany_portal.settings import PortalSettings

__all__ = [
    "AdminClient",
    "AgentsClient",
    "AuditClient",
    "BillingClient",
    "DashboardClient",
    "GraphClient",
    "IngestionClient",
    "IntegrationsClient",
    "ModelsClient",
    "NotificationsClient",
    "OutputClient",
    "PortalSettings",
    "Principal",
    "SettingsClient",
    "TeamsClient",
    "TokenError",
    "create_app",
    "issue_token",
    "verify_token",
]
