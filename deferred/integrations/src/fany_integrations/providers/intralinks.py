"""Intralinks data room provider (AGENTS_18 §2.5).

Thin re-export shim so the provider module lives at the documented path
(``providers/intralinks.py``). The implementation is shared in
:mod:`fany_integrations.providers.oauth_providers` (token-based provider class)
to keep the four provider classes consistent + co-located.
"""

from __future__ import annotations

from fany_integrations.providers.oauth_providers import IntralinksProvider

__all__ = ["IntralinksProvider"]
