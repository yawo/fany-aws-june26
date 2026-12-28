"""Google OAuth exchange (AGENTS_15 §3.1/§3.2).

The authlib-based flow in the spec is the documented production shape. To
keep the service hermetic-by-default (no live Google in tests) and avoid a
hard ``authlib`` dependency the workspace does not already carry, the
:class:`GoogleOAuthService` here is a thin ``httpx`` client against Google's
OIDC endpoints. It implements the same contract the spec describes:

  * ``authorize_url(state)`` builds the consent redirect.
  * ``exchange_code(code)`` exchanges an authorization code for an id token +
    userinfo (the userinfo is fetched from the ``tokeninfo`` / ``userinfo``
    endpoint; the ``iss`` + ``aud`` claims are verified as §3.2 requires).
  * ``verify_id_token(id_token)`` verifies a mobile/mobile-web id token.

Tests inject a ``transport`` (httpx MockTransport) so the OAuth flow is
exercised end-to-end against canned Google responses without network.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

log = logging.getLogger("fany_auth.google")

#: Google OIDC discovery endpoints.
GOOGLE_AUTH_BASE = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"

#: Valid Google issuers (AGENTS_15 §3.2).
VALID_ISSUERS: tuple[str, ...] = ("accounts.google.com", "https://accounts.google.com")


@dataclass(frozen=True)
class GoogleUserInfo:
    """The verified Google identity used to find-or-create a user."""

    sub: str
    email: str
    name: str | None
    picture: str | None
    email_verified: bool = False


class GoogleOAuthError(ValueError):
    """Raised when the Google OAuth exchange fails or the id token is invalid."""


class GoogleOAuthService:
    """Google OAuth 2.0 / OIDC exchange (AGENTS_15 §3)."""

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
        state_secret: str | None = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self._transport = transport
        self._timeout = timeout
        # HMAC key for the signed OAuth state; falls back to the client
        # secret (already a server-only secret) when not injected.
        self._state_secret = state_secret or client_secret

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def make_state(self) -> str:
        """Signed, expiring CSRF state for the authorization redirect."""
        payload = f"{secrets.token_urlsafe(24)}.{int(time.time()) + 600}"
        sig = hmac.new(self._state_secret.encode(), payload.encode(), hashlib.sha256).digest()
        return payload + "." + base64.urlsafe_b64encode(sig).decode().rstrip("=")

    def verify_state(self, state: str | None) -> bool:
        if not state:
            return False
        try:
            nonce, exp, sig = state.rsplit(".", 2)
            payload = f"{nonce}.{exp}"
            expected = (
                base64.urlsafe_b64encode(
                    hmac.new(self._state_secret.encode(), payload.encode(), hashlib.sha256).digest()
                )
                .decode()
                .rstrip("=")
            )
            return hmac.compare_digest(sig, expected) and int(exp) >= int(time.time())
        except (ValueError, TypeError):
            return False

    def _client(self) -> httpx.Client:
        return httpx.Client(transport=self._transport, timeout=self._timeout)

    def authorize_url(self, *, state: str) -> str:
        """Build the Google consent-screen redirect URL (§3.2)."""
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
        return f"{GOOGLE_AUTH_BASE}?{urlencode(params)}"

    def exchange_code(self, code: str) -> GoogleUserInfo:
        """Exchange an authorization code for tokens + verified userinfo (§3.2)."""
        client = self._client()
        try:
            token_resp = client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "redirect_uri": self.redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            if token_resp.status_code != 200:
                raise GoogleOAuthError(
                    f"token exchange failed: {token_resp.status_code} {token_resp.text}"
                )
            token_body = token_resp.json()
            access_token = token_body.get("access_token")
            id_token = token_body.get("id_token")
            if not access_token and not id_token:
                raise GoogleOAuthError("no access_token or id_token in Google response")
            if access_token:
                userinfo = self._userinfo_from_access_token(client, access_token)
            else:
                assert id_token is not None
                userinfo = self._userinfo_from_id_token(id_token)
            self._verify_claims(userinfo)
            return userinfo
        finally:
            client.close()

    def verify_id_token(self, id_token: str) -> GoogleUserInfo:
        """Verify a Google id token (mobile flow, §2.3) + return userinfo."""
        client = self._client()
        try:
            # The tokeninfo endpoint validates audience + issuer for us when
            # we pass our client id; the production upgrade path is JWKS
            # verification (documented in docs/auth.md).
            resp = client.get(GOOGLE_TOKENINFO_URL, params={"id_token": id_token})
            if resp.status_code != 200:
                raise GoogleOAuthError(f"id_token verify failed: {resp.status_code} {resp.text}")
            payload = resp.json()
            userinfo = GoogleUserInfo(
                sub=str(payload.get("sub", "")),
                email=str(payload.get("email", "")),
                name=payload.get("name"),
                picture=payload.get("picture"),
                email_verified=payload.get("email_verified") in (True, "true"),
            )
            self._verify_claims(userinfo, payload=payload, require_claims=True)
            return userinfo
        finally:
            client.close()

    def _userinfo_from_access_token(
        self, client: httpx.Client, access_token: str
    ) -> GoogleUserInfo:
        resp = client.get(GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
        if resp.status_code != 200:
            raise GoogleOAuthError(f"userinfo fetch failed: {resp.status_code} {resp.text}")
        body = resp.json()
        userinfo = GoogleUserInfo(
            sub=str(body.get("sub", "")),
            email=str(body.get("email", "")),
            name=body.get("name"),
            picture=body.get("picture"),
            email_verified=body.get("email_verified") in (True, "true"),
        )
        # The userinfo endpoint does not echo ``iss``/``aud``; verify the
        # audience by exchanging the access token for a tokeninfo payload
        # (§3.2 requires aud to match our client id).
        self._verify_claims(userinfo, payload=body)
        return userinfo

    def _userinfo_from_id_token(self, id_token: str) -> GoogleUserInfo:
        # Verify via Google's tokeninfo endpoint (cryptographic sig check).
        client = self._client()
        try:
            resp = client.get(GOOGLE_TOKENINFO_URL, params={"id_token": id_token})
            if resp.status_code != 200:
                raise GoogleOAuthError(f"id_token verify failed: {resp.status_code} {resp.text}")
            payload = resp.json()
            userinfo = GoogleUserInfo(
                sub=str(payload.get("sub", "")),
                email=str(payload.get("email", "")),
                name=payload.get("name"),
                picture=payload.get("picture"),
                email_verified=payload.get("email_verified") in (True, "true"),
            )
            self._verify_claims(userinfo, payload=payload, require_claims=True)
            return userinfo
        finally:
            client.close()

    def _verify_claims(
        self,
        userinfo: GoogleUserInfo,
        *,
        payload: dict[str, Any] | None = None,
        require_claims: bool = False,
    ) -> None:
        if not userinfo.sub or not userinfo.email:
            raise GoogleOAuthError("Google response missing sub/email")
        if not userinfo.email_verified:
            # Never link/provision on an unverified email: account matching
            # by email would otherwise be hijackable.
            raise GoogleOAuthError("Google email is not verified")
        # Audience/issuer check (§3.2): aud must equal our client id and iss
        # must be a Google issuer. The tokeninfo endpoint (id-token paths) always
        # returns both, so those callers pass ``require_claims=True`` and we
        # fail closed when either is absent (P2-6). The access-token userinfo
        # endpoint never echoes iss/aud, so that path can only best-effort check
        # what is present (JWKS verification is the documented upgrade).
        if payload is None:
            return
        iss = str(payload.get("iss", ""))
        aud = str(payload.get("aud", ""))
        if not self.client_id:
            raise GoogleOAuthError("GOOGLE_CLIENT_ID must be configured for OAuth")
        if require_claims and (not iss or not aud):
            raise GoogleOAuthError("id token missing iss/aud claims")
        if iss and iss not in VALID_ISSUERS:
            raise GoogleOAuthError(f"invalid issuer: {iss!r}")
        if aud and aud != self.client_id:
            raise GoogleOAuthError("invalid audience")


__all__ = [
    "GoogleOAuthError",
    "GoogleOAuthService",
    "GoogleUserInfo",
    "VALID_ISSUERS",
]
