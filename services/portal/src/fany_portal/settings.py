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
        if auth_key is not None:
            self.auth_key = auth_key
        if portal_dist_dir is not None:
            self.portal_dist_dir = portal_dist_dir


__all__ = ["PortalSettings"]
