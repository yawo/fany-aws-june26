"""BFF auth (AGENTS_10).

v1 choice: stateless email magic-link tokens are heavier than the MVP needs,
so the BFF uses a signed short-lived bearer token (HMAC over a small
``Principal`` payload). This keeps the success criteria honest:

    * unauthenticated requests to the BFF return 401;
    * cross-deal access returns 403.

The signing scheme is documented in ``docs/portal_auth.md``. OIDC is the
documented production upgrade path (see that file); v1 ships the simpler
signed-token mode because there is no identity provider wired into the
demo stack yet, and the PRD explicitly allowed "pick the simpler for v1".
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass

#: Token lifetime in seconds (1 hour). Short-lived BFF tokens only (PRD).
TOKEN_TTL_SECONDS: int = 3600

#: Default dev signing key. Production overrides via ``FANY_PORTAL_AUTH_KEY``.
DEFAULT_AUTH_KEY: str = "fany-portal-dev-auth-key"


@dataclass(frozen=True)
class Principal:
    """The authenticated browser principal the BFF authorises per request."""

    user_id: str
    client_id: str
    #: Deals this principal may open. ``None`` = every deal of the client; an
    #: empty set = none. Fail closed: a code path that forgets the list (a dev
    #: mint, a future SSO path) grants nothing (REVIEW_OPUS_OCT M1).
    deal_ids: frozenset[str] | None = None
    #: Organisation the principal belongs to (from the verified AGENTS_15 JWT
    #: on the real-login path; falls back to ``user_id`` on the dev-token path).
    org_id: str = ""
    #: RBAC role from the verified JWT ("analyst" | "admin"); dev tokens default
    #: to "analyst" so a self-minted token can never reach admin routes.
    role: str = "analyst"

    def can_access_deal(self, deal_id: str) -> bool:
        return self.deal_ids is None or deal_id in self.deal_ids

    def deal_list(self) -> list[str] | None:
        """The allow-list as a sorted list, ``None`` when unrestricted."""
        return None if self.deal_ids is None else sorted(self.deal_ids)


class TokenError(ValueError):
    """Raised when a bearer token is missing, malformed, expired, or bad."""


def _sign(key: str, message: str) -> str:
    return hmac.new(key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()


def issue_token(principal: Principal, *, key: str | None = None, now: float | None = None) -> str:
    """Return a ``<payload>.<sig>`` bearer token for ``principal``.

    The payload is a compact JSON object (base64url, no padding) carrying the
    user/client ids, the explicit deal allow-list, and an expiry timestamp.
    """
    secret = key or DEFAULT_AUTH_KEY
    issued_at = int(now if now is not None else time.time())
    payload = {
        "sub": principal.user_id,
        "client": principal.client_id,
        "deals": principal.deal_list(),
        "org": principal.org_id,
        "role": principal.role,
        "iat": issued_at,
        "exp": issued_at + TOKEN_TTL_SECONDS,
    }
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    import base64

    body_b64 = base64.urlsafe_b64encode(body.encode("utf-8")).decode("ascii").rstrip("=")
    sig = _sign(secret, body_b64)
    return f"{body_b64}.{sig}"


def verify_token(token: str, *, key: str | None = None, now: float | None = None) -> Principal:
    """Verify a bearer token and return the principal.

    Raises :class:`TokenError` on any failure (bad signature, expired, ...).
    """
    secret = key or DEFAULT_AUTH_KEY
    if not token or "." not in token:
        raise TokenError("malformed token")
    body_b64, _, sig = token.partition(".")
    expected = _sign(secret, body_b64)
    if not hmac.compare_digest(expected, sig):
        raise TokenError("bad signature")
    import base64

    padding = "=" * (-len(body_b64) % 4)
    try:
        raw = base64.urlsafe_b64decode(body_b64 + padding).decode("utf-8")
        payload = json.loads(raw)
    except (ValueError, json.JSONDecodeError) as exc:
        raise TokenError("malformed payload") from exc
    current = int(now if now is not None else time.time())
    exp = int(payload.get("exp", 0))
    if current >= exp:
        raise TokenError("expired")
    deals = payload.get("deals")
    return Principal(
        user_id=str(payload.get("sub", "")),
        client_id=str(payload.get("client", "")),
        deal_ids=None if deals is None else frozenset(str(d) for d in deals),
        org_id=str(payload.get("org", "")),
        role=str(payload.get("role", "analyst")),
    )


__all__ = [
    "DEFAULT_AUTH_KEY",
    "Principal",
    "TOKEN_TTL_SECONDS",
    "TokenError",
    "issue_token",
    "verify_token",
]
