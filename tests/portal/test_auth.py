"""BFF auth primitives: token issue/verify, expiry, principal scoping (AGENTS_10)."""

from __future__ import annotations

import time

from fany_portal.auth import (
    DEFAULT_AUTH_KEY,
    Principal,
    TokenError,
    issue_token,
    verify_token,
)


def test_issue_and_verify_roundtrip() -> None:
    principal = Principal(user_id="analyst-1", client_id="client-7")
    token = issue_token(principal)
    out = verify_token(token)
    assert out.user_id == "analyst-1"
    assert out.client_id == "client-7"
    assert out.deal_ids is None  # unrestricted within the client


def test_token_is_signed_and_tamper_resistant() -> None:
    principal = Principal(user_id="analyst-1", client_id="client-7")
    token = issue_token(principal)
    body, _, sig = token.partition(".")
    tampered = f"{body}.deadbeef"
    try:
        verify_token(tampered)
    except TokenError as exc:
        assert "signature" in str(exc).lower()
    else:  # pragma: no cover - defensive
        raise AssertionError("tampered token must not verify")


def test_expired_token_rejected() -> None:
    principal = Principal(user_id="analyst-1", client_id="client-7")
    issued = time.time() - 7200  # 2h ago
    token = issue_token(principal, now=issued)
    try:
        verify_token(token, now=time.time())
    except TokenError as exc:
        assert "expired" in str(exc).lower()
    else:  # pragma: no cover
        raise AssertionError("expired token must not verify")


def test_principal_deal_scoping() -> None:
    p_open = Principal(user_id="a", client_id="c")
    assert p_open.can_access_deal("any-deal")  # deal_ids=None = all the client's deals
    # REVIEW_OPUS_OCT M1: an empty allow-list fails closed.
    p_none = Principal(user_id="a", client_id="c", deal_ids=frozenset())
    assert not p_none.can_access_deal("any-deal")
    assert verify_token(issue_token(p_none)).deal_ids == frozenset()
    p_scoped = Principal(user_id="a", client_id="c", deal_ids=frozenset({"deal-1"}))
    assert p_scoped.can_access_deal("deal-1")
    assert not p_scoped.can_access_deal("deal-2")


def test_token_carries_deal_allowlist() -> None:
    principal = Principal(user_id="a", client_id="c", deal_ids=frozenset({"d1", "d2"}))
    token = issue_token(principal)
    out = verify_token(token)
    assert out.deal_ids == frozenset({"d1", "d2"})


def test_key_isolation() -> None:
    principal = Principal(user_id="a", client_id="c")
    token = issue_token(principal, key="other-key")
    try:
        verify_token(token, key=DEFAULT_AUTH_KEY)
    except TokenError:
        return
    raise AssertionError("token signed with a different key must not verify")
