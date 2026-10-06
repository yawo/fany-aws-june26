"""An empty deal allow-list grants nothing (REVIEW_OPUS_OCT M1)."""

from __future__ import annotations

from fany_dashboard.api.app import _principal_from_headers
from fany_portal.clients import _dashboard_headers


def test_header_absent_is_unrestricted_but_empty_header_is_no_deals() -> None:
    assert _principal_from_headers("u", "c", None).can_see("any")
    assert not _principal_from_headers("u", "c", "").can_see("any")
    scoped = _principal_from_headers("u", "c", "d1,d2")
    assert scoped.can_see("d1") and not scoped.can_see("d3")


def test_bff_sends_an_empty_allow_list_instead_of_dropping_it() -> None:
    assert "X-Deal-Ids" not in _dashboard_headers("u", "c", None)
    assert _dashboard_headers("u", "c", [])["X-Deal-Ids"] == ""
