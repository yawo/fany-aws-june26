"""Footnote/disclosure extractor (AGENTS_03).

Maps footnotes and disclosures to the line items they reference. Footnotes
appear as text blocks in the Docling payload; we identify them by their leading
marker ("Note N", "(N)", "(a)", "*", "†") and treat the rest of the block as
the qualifying text. References are detected by matching reported labels or
canonical IFRS names mentioned in the footnote text.

Disclosures are longer blocks under a disclosure-style heading ("Accounting
policies", "Contingent liabilities", "Related parties"). Both produce nodes
that the linker can connect to line items via QUALIFIES / EXPLAINS edges.
"""

from __future__ import annotations

import re
from typing import Any

from fany_graph.extraction.models import (
    ExtractedDisclosure,
    ExtractedFootnote,
    ExtractedLineItem,
    Provenance,
)

#: Leading footnote markers: "Note 1", "1)", "(1)", "(a)", "*", "†", "1.".
_FOOTNOTE_MARKER_RE = re.compile(
    r"^\s*(?:note\s+\d+|\(\d+[a-z]?\)|\d+[)\.]|[a-z]\)|[*\u2020\u2021])\s*",
    re.I,
)

#: Disclosure-style section headings.
_DISCLOSURE_HEADING_RE = re.compile(
    r"\b(accounting\s+polic(?:y|ies)|contingent\s+liabilit(?:y|ies)|"
    r"related\s+part(?:y|ies)|commitments|subsequent\s+events|"
    r"segment\s+reporting|goodwill|intangible\s+assets)\b",
    re.I,
)


def _text_blocks(payload: dict[str, Any]) -> list[dict[str, Any]]:
    return list(payload.get("text_blocks") or [])


def find_references(text: str, line_items: list[ExtractedLineItem]) -> list[str]:
    """Return the reported labels / canonical names mentioned in ``text``.

    Matches are case-insensitive and diacritic-folded so a footnote mentioning
    "Chiffre d'affaires" or "Revenue" links to the corresponding line item.
    """
    folded = _fold(text)
    refs: list[str] = []
    seen: set[str] = set()
    for item in line_items:
        for candidate in (item.reported_label, item.canonical_ifrs):
            if candidate and _fold(candidate) and _fold(candidate) in folded:
                key = candidate
                if key not in seen:
                    seen.add(key)
                    refs.append(key)
    return refs


def _fold(text: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()


def extract_footnotes(
    payload: dict[str, Any],
    *,
    document_ulid: str,
    line_items: list[ExtractedLineItem],
) -> list[ExtractedFootnote]:
    """Extract footnote blocks that reference line items.

    A text block is a footnote candidate when its leading marker matches
    :data:`_FOOTNOTE_MARKER_RE` and it references at least one line item. Each
    carries the page reference of its text block.
    """
    footnotes: list[ExtractedFootnote] = []
    for block in _text_blocks(payload):
        text = str(block.get("text") or "").strip()
        if not text or not _FOOTNOTE_MARKER_RE.search(text):
            continue
        refs = find_references(text, line_items)
        if not refs:
            continue
        page = int(block.get("page") or 1)
        footnotes.append(
            ExtractedFootnote(
                text=text,
                references=refs,
                provenance=_provenance(document_ulid, page, block.get("bbox")),
            )
        )
    return footnotes


def extract_disclosures(
    payload: dict[str, Any],
    *,
    document_ulid: str,
    line_items: list[ExtractedLineItem],
) -> list[ExtractedDisclosure]:
    """Extract disclosure sections that reference line items.

    Disclosure blocks are headed by a disclosure keyword and contain at least
    one line-item reference. The block text up to the next heading forms the
    disclosure body.
    """
    disclosures: list[ExtractedDisclosure] = []
    blocks = _text_blocks(payload)
    for idx, block in enumerate(blocks):
        text = str(block.get("text") or "").strip()
        if not text:
            continue
        heading_match = _DISCLOSURE_HEADING_RE.search(text)
        if heading_match is None:
            continue
        body = text
        # Append the next block if it looks like a continuation (no heading).
        if idx + 1 < len(blocks):
            nxt = str(blocks[idx + 1].get("text") or "").strip()
            if nxt and not _DISCLOSURE_HEADING_RE.search(nxt):
                body = f"{body}\n{nxt}"
        refs = find_references(body, line_items)
        if not refs:
            continue
        page = int(block.get("page") or 1)
        disclosures.append(
            ExtractedDisclosure(
                title=heading_match.group(0),
                text=body,
                references=refs,
                provenance=_provenance(document_ulid, page, block.get("bbox")),
            )
        )
    return disclosures


def _provenance(  # noqa: N802 - thin wrapper for bbox coercion
    document_ulid: str, page: int, bbox: Any
) -> Provenance:
    """Build a Provenance, coercing bbox lists into tuples."""
    box: tuple[float, float, float, float] | None = None
    if isinstance(bbox, list | tuple) and len(bbox) == 4:
        box = tuple(float(v) for v in bbox)  # type: ignore[assignment]
    return Provenance(source_document_ulid=document_ulid, page=page, bbox=box)
