"""Settings service routes (AGENTS_13).

``GET  /settings``                -> full preference envelope.
``PUT  /settings/notifications``  -> notifications section.
``PUT  /settings/analysis``      -> analysis_defaults section.
``PUT  /settings/exports``       -> export_formats section.
``PUT  /settings/appearance``     -> appearance section.

Each PUT merges the supplied fields over the persisted section so a caller may
patch a single field without resending the whole section (the merge keeps the
documented defaults for any omitted field). The ``X-User-Id`` header carries
the principal the BFF resolved from the bearer token; the service never trusts
a browser-supplied user id (mirrors the AGENTS_12 dashboard scoping).
"""

from fany_settings.routes.preferences import register_routes

__all__ = ["register_routes"]
