"""The Fany app: every deployed service in ONE process (REVIEW_OPUS_OCT H2).

    python infra/app_main.py          # or the `app` service in docker-compose

Replaces 14 per-service containers. The service packages stay plain Python
modules behind their own FastAPI apps; this runner serves each one from a
uvicorn server on a loopback port, each in its own thread with its own event
loop, and points every ``<SERVICE>_BASE_URL`` at that port. Only the portal
BFF listens on the public interface.

One event loop per service is deliberate: the BFF's async routes call other
services with blocking clients, so mounting everything on one loop would
deadlock on the first self-call. Loopback HTTP keeps the existing client
contracts working unchanged; collapsing those clients into direct calls is
follow-up work, one seam at a time.

Deferred (not started, off the deploy path): teams, integrations, branding
(``deferred/``) and SAML (``FANY_ENABLE_SAML`` on the auth service).
"""

from __future__ import annotations

import logging
import os
import threading

#: (env prefix, ASGI import path, loopback port). ``*`` marks an app factory.
SERVICES: tuple[tuple[str, str, int], ...] = (
    ("INGESTION", "fany_ingestion.app:app", 8081),
    ("GRAPH", "fany_graph.api.app:app", 8082),
    ("RULES", "fany_rules.api.app:app", 8084),
    ("AGENTS", "fany_agents.api.app:app", 8085),
    ("MODELS", "*fany_models.api.app:create_app", 8086),
    ("AUDIT", "fany_audit.api.app:app", 8087),
    ("OUTPUT", "fany_output.api.app:app", 8088),
    ("DASHBOARD", "fany_dashboard.api.app:app", 8090),
    ("SETTINGS", "fany_settings.api.app:app", 8091),
    ("ADMIN", "fany_admin.api.app:app", 8092),
    ("AUTH", "fany_auth.api.app:app", 8093),
    ("BILLING", "fany_billing.api.app:app", 8094),
    ("NOTIFICATIONS", "fany_notifications.api.app:app", 8098),
)

#: The public entrypoint (browser-facing BFF + SPA).
PORTAL: tuple[str, str, int] = ("PORTAL", "fany_portal.api.app:app", 8089)

#: Built but not deployed (REVIEW_OPUS_OCT H2): the BFF degrades without them.
DEFERRED: tuple[str, ...] = ("TEAMS", "INTEGRATIONS", "BRANDING")

log = logging.getLogger("fany.app")


def configure_env() -> None:
    """Point every service's base URL at its in-process loopback server.

    Must run before any service module is imported (they read env at import).
    An explicitly set ``<SERVICE>_BASE_URL`` still wins — except legacy
    per-service docker hostnames (``http://auth:8093``) copied from an old
    .env.example: those containers no longer exist, so they are rewritten
    to the in-process loopback server instead of failing DNS at runtime.
    """
    from urllib.parse import urlparse

    for prefix, _target, port in (*SERVICES, PORTAL):
        key = f"{prefix}_BASE_URL"
        current = os.environ.get(key, "")
        if not current or urlparse(current).hostname == prefix.lower():
            os.environ[key] = f"http://127.0.0.1:{port}"
    os.environ.setdefault("OTEL_SERVICE_NAME", "fany-app")
    # Specialists call the configured judgment LLM (REVIEW_OPUS_OCT C5);
    # hermetic tests leave it unset. FANY_SPECIALIST_LLM=0 opts out.
    os.environ.setdefault("FANY_SPECIALIST_LLM", "1")


def _server(target: str, host: str, port: int) -> object:
    import uvicorn

    factory = target.startswith("*")
    config = uvicorn.Config(
        target.lstrip("*"),
        host=host,
        port=port,
        factory=factory,
        log_level=os.environ.get("FANY_LOG_LEVEL", "info").lower(),
    )
    return uvicorn.Server(config)


def main() -> None:
    configure_env()
    for prefix, target, port in SERVICES:
        server = _server(target, "127.0.0.1", port)
        thread = threading.Thread(target=server.run, name=f"fany-{prefix.lower()}", daemon=True)  # type: ignore[attr-defined]
        thread.start()
        log.info("started %s on 127.0.0.1:%d", prefix.lower(), port)
    _prefix, target, port = PORTAL
    public_port = int(os.environ.get("PORTAL_PORT", port))
    # The portal runs in the main thread: it owns signal handling, and the
    # process exits (taking the daemon service threads with it) when it stops.
    _server(target, "0.0.0.0", public_port).run()  # type: ignore[attr-defined]


if __name__ == "__main__":
    main()
