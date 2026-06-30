"""OIDC integration (AGENTS_16 §2.5 + §2.8).

OIDC is the modern SSO path (Google/Microsoft/Azure AD). v1 ships a thin
OAuth2/OIDC client over ``httpx``: discovery, authorize redirect, token
exchange, and userinfo fetch. The discovery + JWKS verify is the documented
production upgrade; the hermetic path trusts the issuer's tokeninfo endpoint
(mirrors the AGENTS_15 Google OAuth hermetic posture).
"""

from __future__ import annotations

import logging
import urllib.parse
from dataclasses import dataclass
from typing import Any, cast

import httpx

from fany_auth.models.sso import SsoConfigPayload

log = logging.getLogger("fany_auth.oidc")


class OidcError(ValueError):
    """Raised when an OIDC flow cannot be initiated or completed."""


@dataclass(frozen=True)
class OidcUserInfo:
    sub: str
    email: str | None
    name: str | None
    groups: list[str]


class OidcService:
    """OIDC authorize + token + userinfo (AGENTS_16 §2.8)."""

    def __init__(self, *, client: httpx.Client | None = None) -> None:
        self._client = client

    def _http(self) -> httpx.Client:
        if self._client is not None:
            return self._client
        return httpx.Client(timeout=10.0)

    def get_authorize_url(
        self,
        *,
        config: SsoConfigPayload,
        redirect_uri: str,
        state: str,
    ) -> str:
        if not config.discovery_url or not config.client_id:
            raise OidcError("OIDC discovery_url + client_id required")
        params = {
            "response_type": "code",
            "client_id": config.client_id,
            "redirect_uri": redirect_uri,
            "scope": "openid email profile",
            "state": state,
        }
        sep = "&" if "?" in config.discovery_url else "?"
        return f"{config.discovery_url}{sep}{urllib.parse.urlencode(params)}"

    def exchange_code(
        self,
        *,
        config: SsoConfigPayload,
        code: str,
        redirect_uri: str,
    ) -> dict[str, Any]:
        if not config.discovery_url or not config.client_id or not config.client_secret:
            raise OidcError("OIDC discovery_url + client_id + client_secret required")
        # Resolve the token endpoint from the discovery doc (or assume the
        # discovery_url is itself the token endpoint in the hermetic path).
        token_url = self._resolve_token_endpoint(config.discovery_url)
        resp = self._http().post(
            token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": config.client_id,
                "client_secret": config.client_secret,
            },
        )
        if resp.status_code != 200:
            raise OidcError(f"token exchange failed: {resp.status_code} {resp.text}")
        data = resp.json()
        return cast("dict[str, Any]", data)

    def fetch_userinfo(self, *, config: SsoConfigPayload, access_token: str) -> OidcUserInfo:
        discovery_url = config.discovery_url
        if not discovery_url:
            raise OidcError("OIDC discovery_url required")
        userinfo_url = self._resolve_userinfo_endpoint(discovery_url)
        resp = self._http().get(userinfo_url, headers={"Authorization": f"Bearer {access_token}"})
        if resp.status_code != 200:
            raise OidcError(f"userinfo failed: {resp.status_code} {resp.text}")
        data = resp.json()
        return OidcUserInfo(
            sub=str(data.get("sub", "")),
            email=data.get("email"),
            name=data.get("name"),
            groups=list(data.get("groups", []) or []),
        )

    def _resolve_token_endpoint(self, discovery_url: str) -> str:
        # v1: assume the discovery_url is the token endpoint (hermetic mock).
        # The production upgrade fetches the OIDC discovery doc and reads
        # ``token_endpoint``.
        return discovery_url

    def _resolve_userinfo_endpoint(self, discovery_url: str) -> str:
        # v1: append ``/userinfo`` to the discovery_url (hermetic mock). The
        # production upgrade reads ``userinfo_endpoint`` from the discovery doc.
        if discovery_url.endswith("/token") or discovery_url.endswith("/userinfo"):
            return discovery_url.replace("/token", "/userinfo")
        return f"{discovery_url.rstrip('/')}/userinfo"


__all__ = ["OidcError", "OidcService", "OidcUserInfo"]
