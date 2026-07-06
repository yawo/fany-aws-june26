"""BFF settings (AGENTS_10).

The BFF only needs upstream base URLs + an auth signing key. It deliberately
does not import the full ``fany_config.Settings`` (which requires DB/MinIO
creds the portal has no business knowing) so the BFF stays a thin gateway.
"""

from __future__ import annotations

import os


class PortalSettings:
    """Env-driven BFF settings (no validation framework needed at this scale).

    Each field defaults from the environment at class-definition time; the
    constructor accepts overrides so tests (and operators) can pin a value
    without touching ``os.environ`` (e.g. point the BFF at a built SPA dist).
    """

    ingestion_base_url: str = os.environ.get("INGESTION_BASE_URL", "http://ingestion:8081")
    graph_base_url: str = os.environ.get("GRAPH_BASE_URL", "http://graph:8082")
    agents_base_url: str = os.environ.get("AGENTS_BASE_URL", "http://agents:8085")
    models_base_url: str = os.environ.get("MODELS_BASE_URL", "http://models:8086")
    audit_base_url: str = os.environ.get("AUDIT_BASE_URL", "http://audit:8087")
    output_base_url: str = os.environ.get("OUTPUT_BASE_URL", "http://output:8088")
    dashboard_base_url: str = os.environ.get("DASHBOARD_BASE_URL", "http://dashboard:8090")
    settings_base_url: str = os.environ.get("SETTINGS_BASE_URL", "http://settings:8091")
    admin_base_url: str = os.environ.get("ADMIN_BASE_URL", "http://admin:8092")
    auth_base_url: str = os.environ.get("AUTH_BASE_URL", "http://auth:8093")
    billing_base_url: str = os.environ.get("BILLING_BASE_URL", "http://billing:8094")
    teams_base_url: str = os.environ.get("TEAMS_BASE_URL", "http://teams:8095")
    integrations_base_url: str = os.environ.get("INTEGRATIONS_BASE_URL", "http://integrations:8096")
    branding_base_url: str = os.environ.get("BRANDING_BASE_URL", "http://branding:8097")
    notifications_base_url: str = os.environ.get("NOTIFICATIONS_BASE_URL", "http://notifications:8098")
    rules_base_url: str = os.environ.get("RULES_BASE_URL", "http://rules:8084")
    auth_key: str = os.environ.get("FANY_PORTAL_AUTH_KEY", "fany-portal-dev-auth-key")
    portal_dist_dir: str = os.environ.get("FANY_PORTAL_DIST", "")

    def __init__(
        self,
        *,
        ingestion_base_url: str | None = None,
        graph_base_url: str | None = None,
        agents_base_url: str | None = None,
        models_base_url: str | None = None,
        audit_base_url: str | None = None,
        output_base_url: str | None = None,
        dashboard_base_url: str | None = None,
        settings_base_url: str | None = None,
        admin_base_url: str | None = None,
        auth_base_url: str | None = None,
        billing_base_url: str | None = None,
       teams_base_url: str | None = None,
        integrations_base_url: str | None = None,
        branding_base_url: str | None = None,
        notifications_base_url: str | None = None,
        rules_base_url: str | None = None,
       auth_key: str | None = None,
       portal_dist_dir: str | None = None,
   ) -> None:
        if ingestion_base_url is not None:
            self.ingestion_base_url = ingestion_base_url
        if graph_base_url is not None:
            self.graph_base_url = graph_base_url
        if agents_base_url is not None:
            self.agents_base_url = agents_base_url
        if models_base_url is not None:
            self.models_base_url = models_base_url
        if audit_base_url is not None:
            self.audit_base_url = audit_base_url
        if output_base_url is not None:
            self.output_base_url = output_base_url
        if dashboard_base_url is not None:
            self.dashboard_base_url = dashboard_base_url
        if settings_base_url is not None:
            self.settings_base_url = settings_base_url
        if admin_base_url is not None:
            self.admin_base_url = admin_base_url
        if auth_base_url is not None:
            self.auth_base_url = auth_base_url
        if billing_base_url is not None:
            self.billing_base_url = billing_base_url
        if teams_base_url is not None:
            self.teams_base_url = teams_base_url
        if integrations_base_url is not None:
            self.integrations_base_url = integrations_base_url
        if branding_base_url is not None:
            self.branding_base_url = branding_base_url
        if notifications_base_url is not None:
            self.notifications_base_url = notifications_base_url
        if rules_base_url is not None:
            self.rules_base_url = rules_base_url
        if auth_key is not None:
            self.auth_key = auth_key
        if portal_dist_dir is not None:
            self.portal_dist_dir = portal_dist_dir


    def validate_production(self) -> None:
        """Refuse to boot with default auth key in production."""
        env = os.environ.get("FANY_ENV", "production")
        if env != "dev" and self.auth_key == "fany-portal-dev-auth-key":
            raise RuntimeError("FANY_PORTAL_AUTH_KEY must be set in production")


__all__ = ["PortalSettings"]
