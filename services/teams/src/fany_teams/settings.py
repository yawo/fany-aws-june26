"""Teams service settings (AGENTS_17 §4).

Env-driven; deliberately does not import ``fany_config.Settings`` (which
requires DB/MinIO creds the teams service does not own) so the teams service
stays focused on team + membership + permission state. The shared ``ULID`` +
``new_id`` helpers come from ``fany_config`` so ids stay canonical across the
platform.

Hermetic by default: when ``TEAMS_DATABASE_URL`` is unset the
:class:`InMemoryTeamsStore` is used so the service + tests boot without a
live postgres (mirrors AGENTS_08/13/14/15/16).
"""

from __future__ import annotations

import os


class TeamsSettings:
    """Env-driven teams service settings.

    Each field reads the environment at construction time; the constructor
    accepts overrides so tests can pin a value without touching ``os.environ``.
    """

    def __init__(
        self,
        *,
        database_url: str | None = None,
        audit_base_url: str | None = None,
    ) -> None:
        self.database_url = (
            database_url if database_url is not None else (os.environ.get("TEAMS_DATABASE_URL", ""))
        )
        #: Base URL of the AGENTS_08 audit service (team actions emit audit
        #: events). Empty -> the NullAuditEventSink is used (hermetic).
        self.audit_base_url = (
            audit_base_url if audit_base_url is not None else os.environ.get("AUDIT_BASE_URL", "")
        )


__all__ = ["TeamsSettings"]
