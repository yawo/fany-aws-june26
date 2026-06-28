"""Deterministic ULID helpers for the graph write path.

AGENTS_03 writes extracted entities (LineItem, Footnote, Disclosure,
ManagementStatement, ExternalSignal) that must be idempotent on
``(source_document_ulid, page, label)`` so a resumed linker run never
duplicates nodes. We derive a stable ULID from that key by hashing it into a
16-byte payload and wrapping it with the current timestamp prefix the ULID
library expects, then encoding as Crockford base32.

This keeps the provenance key human-auditable: two runs over the same fixture
produce the same node ULID, and the read API returns exactly one node per
extracted fact.
"""

from __future__ import annotations

import hashlib

from ulid import ULID


def deterministic_id(
    *,
    source: str,
    page: int,
    label: str,
    canonical_ifrs: str = "",
    salt: str = "fany-extract-v1",
) -> str:
    """Return a stable 26-char ULID for an extracted entity.

    The key is ``(source_document_ulid, page, label, canonical_ifrs)``; the
    optional ``canonical_ifrs`` disambiguates two line items on the same page
    (e.g. revenue vs cost of sales both reported on page 4). ``salt`` is a
    versioned namespace so the same key under a future extractor version does
    not collide with today's nodes.
    """
    key = f"{salt}|{source}|{page}|{label}|{canonical_ifrs}".encode()
    digest = hashlib.sha256(key).digest()[:16]
    return str(ULID.from_bytes(digest))
