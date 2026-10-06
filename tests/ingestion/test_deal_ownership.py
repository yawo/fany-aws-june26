"""Uploading to a client-chosen deal creates its row; another client's deal is refused.

Documents reference ``deals.ulid``: before this, the first upload to a new
deal violated the foreign key on Postgres (SQLite tests never enforced it).
"""

from __future__ import annotations

import pytest


def test_first_upload_creates_the_deal_and_a_foreign_deal_is_refused(registry) -> None:  # type: ignore[no-untyped-def]
    deal_id = "01J0DEALOWNED0000000000001"
    doc, created = registry.ingest(
        filename="a.pdf",
        content=b"%PDF-1.4 a",
        mime="application/pdf",
        client_id="c1",
        deal_id=deal_id,
    )
    assert created and doc.deal_id == deal_id
    assert registry.get_deal(deal_id).client_id == "c1"
    with pytest.raises(PermissionError):
        registry.ingest(
            filename="b.pdf",
            content=b"%PDF-1.4 b",
            mime="application/pdf",
            client_id="c2",
            deal_id=deal_id,
        )
