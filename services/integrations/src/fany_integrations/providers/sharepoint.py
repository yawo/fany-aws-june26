"""SharePoint data room provider (AGENTS_18 §2.5).

Thin re-export shim so the provider module lives at the documented path
(``providers/sharepoint.py``). The implementation is shared in
:mod:`fany_integrations.providers.oauth_providers` (OAuth provider class).
"""

from __future__ import annotations

from fany_integrations.providers.oauth_providers import SharePointProvider

__all__ = ["SharePointProvider"]
