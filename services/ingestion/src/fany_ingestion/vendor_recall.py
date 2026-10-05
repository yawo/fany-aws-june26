"""Org-scoped vendor recall (AGENTS_29 — renewal stickiness).

On deal creation, fingerprint-match the target against the org's *own* prior
deals/screens: *"you screened this company in 2025-03 — view the prior 2-pager."*
Daily-use recall is what makes a retainer renew. Recall is **strictly
org-scoped** — a cross-org match would be a confidentiality breach — and the
isolation test says so.

# ponytail: in-memory index; a (org_id, fingerprint) unique index on a
# ``vendor_recall`` table is the durability upgrade when it matters.
"""

from __future__ import annotations

import hashlib
import re
import threading

# Legal-form suffixes stripped before fingerprinting, so "Acme SAS" and
# "acme s.a.s." recall the same target. Lowercased, dots already removed.
_LEGAL_FORMS = {
    "sas",
    "sarl",
    "sa",
    "sca",
    "sasu",
    "eurl",
    "snc",  # FR
    "gmbh",
    "ag",
    "kg",
    "ohg",  # DE
    "ltd",
    "plc",
    "llp",
    "lp",  # UK
    "inc",
    "llc",
    "corp",
    "co",  # US
    "bv",
    "nv",
    "spa",
    "srl",
    "ab",
    "oy",
    "as",  # misc EU
}


def fingerprint(name: str) -> str:
    """Stable fingerprint of a target company name, legal form ignored."""
    lowered = name.lower()
    # Join intra-word punctuation first so "s.a.s." collapses to "sas" (a legal
    # form) rather than splitting into single letters; other symbols separate.
    joined = re.sub(r"[.\-'&]", "", lowered)
    cleaned = re.sub(r"[^a-z0-9\s]", " ", joined)
    tokens = [t for t in cleaned.split() if t and t not in _LEGAL_FORMS]
    normalised = " ".join(tokens)
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]


class VendorRecallIndex:
    """Per-org fingerprint → prior deal ids (never crosses orgs)."""

    def __init__(self) -> None:
        self._by_org: dict[str, dict[str, list[str]]] = {}
        self._lock = threading.RLock()

    def recall(self, org_id: str, target_name: str) -> list[str]:
        """Prior deals in *this org* that match the target's fingerprint."""
        fp = fingerprint(target_name)
        with self._lock:
            return list(self._by_org.get(org_id, {}).get(fp, []))

    def register(self, org_id: str, target_name: str, deal_id: str) -> None:
        """Record that ``deal_id`` (this org) analysed ``target_name``."""
        fp = fingerprint(target_name)
        with self._lock:
            bucket = self._by_org.setdefault(org_id, {}).setdefault(fp, [])
            if deal_id not in bucket:
                bucket.append(deal_id)


_INDEX = VendorRecallIndex()


def get_index() -> VendorRecallIndex:
    return _INDEX


__all__ = ["VendorRecallIndex", "fingerprint", "get_index"]
