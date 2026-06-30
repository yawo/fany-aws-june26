"""Integrations service settings (AGENTS_18 §4).

Env-driven; deliberately does not import ``fany_config.Settings`` (which
requires DB/MinIO creds the integrations service does not own) so the
integrations service stays focused on webhook + data room + API key state.
The shared ``ULID`` + ``new_id`` helpers come from ``fany_config`` so ids stay
canonical across the platform.

Hermetic by default: when ``INTEGRATIONS_DATABASE_URL`` is unset the
:class:`InMemoryIntegrationsStore` is used so the service + tests boot without
a live postgres (mirrors AGENTS_08/13/14/15/16/17).
"""

from __future__ import annotations

import os

#: Webhook retry backoff schedule (seconds): 1m, 5m, 15m, 1h, 6h (AGENTS_18 §2.4).
DEFAULT_WEBHOOK_RETRY_DELAYS = (60, 300, 900, 3600, 21600)


class IntegrationsSettings:
    """Env-driven integrations service settings.

    Each field reads the environment at construction time; the constructor
    accepts overrides so tests can pin a value without touching ``os.environ``.
    """

    def __init__(
        self,
        *,
        database_url: str | None = None,
        webhook_max_retries: int | None = None,
        webhook_retry_delays: tuple[int, ...] | None = None,
        webhook_failure_threshold: int | None = None,
        dataroom_sync_concurrency: int | None = None,
        dataroom_download_chunk_size: int | None = None,
        api_key_salt: str | None = None,
        audit_base_url: str | None = None,
    ) -> None:
        self.database_url = (
            database_url
            if database_url is not None
            else (os.environ.get("INTEGRATIONS_DATABASE_URL", ""))
        )
        self.webhook_max_retries = int(
            webhook_max_retries
            if webhook_max_retries is not None
            else os.environ.get("WEBHOOK_MAX_RETRIES", "5")
        )
        self.webhook_retry_delays = (
            webhook_retry_delays
            if webhook_retry_delays is not None
            else self._parse_retry_delays(
                os.environ.get("WEBHOOK_RETRY_DELAYS", "60,300,900,3600,21600")
            )
        )
        self.webhook_failure_threshold = int(
            webhook_failure_threshold
            if webhook_failure_threshold is not None
            else os.environ.get("WEBHOOK_FAILURE_THRESHOLD", "10")
        )
        self.dataroom_sync_concurrency = int(
            dataroom_sync_concurrency
            if dataroom_sync_concurrency is not None
            else os.environ.get("DATAROOM_SYNC_CONCURRENCY", "5")
        )
        self.dataroom_download_chunk_size = int(
            dataroom_download_chunk_size
            if dataroom_download_chunk_size is not None
            else os.environ.get("DATAROOM_DOWNLOAD_CHUNK_SIZE", str(10 * 1024 * 1024))
        )
        self.api_key_salt = (
            api_key_salt
            if api_key_salt is not None
            else os.environ.get("API_KEY_SALT", "fany-api-key-dev-salt")
        )
        #: Base URL of the AGENTS_08 audit service (integration actions emit
        #: audit events). Empty -> the NullAuditEventSink is used (hermetic).
        self.audit_base_url = (
            audit_base_url if audit_base_url is not None else os.environ.get("AUDIT_BASE_URL", "")
        )

    def validate_production(self) -> None:
        """Refuse to boot with default API key salt in production."""
        env = os.environ.get("FANY_ENV", "production")
        if env == "dev":
            return
        if self.api_key_salt == "fany-api-key-dev-salt":
            raise RuntimeError("API_KEY_SALT must be set in production")

    @staticmethod
    def _parse_retry_delays(raw: str) -> tuple[int, ...]:
        if not raw:
            return DEFAULT_WEBHOOK_RETRY_DELAYS
        try:
            return tuple(int(part) for part in raw.split(",") if part.strip())
        except ValueError:
            return DEFAULT_WEBHOOK_RETRY_DELAYS


__all__ = ["DEFAULT_WEBHOOK_RETRY_DELAYS", "IntegrationsSettings"]
