"""Management statement extractor (AGENTS_03).

Pulls MD&A (Management Discussion & Analysis) sentences that reference
financial figures. The Docling payload's ``text_blocks`` are scanned for
sentences that (a) sit in an MD&A section (heading keyword match) or (b)
contain a numeric figure plus a line-item label mention. Each qualifying
sentence becomes a :class:`ExtractedManagementStatement` node the linker can
connect to line items via EXPLAINS edges.
"""

from __future__ import annotations

import re
from typing import Any

from fany_graph.extraction.footnote import _provenance, find_references
from fany_graph.extraction.models import (
    ExtractedLineItem,
    ExtractedManagementStatement,
)

#: MD&A section heading keywords.
_MDA_HEADING_RE = re.compile(
    r"\b(management\s+(?:report|discussion|analysis)|r(?:e|\\u00e9)sum(?:e|\\u00e9)"
    r"|commentaires\s+de\s+la\s+direction|lagebericht)\b",
    re.I,
)

#: A sentence with a numeric figure (used when no MD&A heading is present).
_FIGURE_SENTENCE_RE = re.compile(
    r"\d{1,3}(?:[.,\s]\d{3})*(?:[.,]\d+)?\s*(?:EUR|\\u20ac|m\\u20ac|million|bn)", re.I
)

#: End-of-sentence splitter.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]


def extract_management(
    payload: dict[str, Any],
    *,
    document_ulid: str,
    line_items: list[ExtractedLineItem],
) -> list[ExtractedManagementStatement]:
    """Extract MD&A sentences that reference financial figures.

    Strategy:
      1. If a text block sits under an MD&A heading, treat all of its
         sentences that reference a line item as management statements.
      2. Otherwise, any sentence containing a numeric figure *and* a
         line-item reference is captured (catches MD&A prose outside a
         formally-headed section).
    """
    blocks = list(payload.get("text_blocks") or [])
    in_mda = False
    statements: list[ExtractedManagementStatement] = []
    for block in blocks:
        text = str(block.get("text") or "").strip()
        if not text:
            continue
        page = int(block.get("page") or 1)
        if _MDA_HEADING_RE.search(text):
            in_mda = True
            continue
        for sentence in _split_sentences(text):
            refs = find_references(sentence, line_items)
            if not refs:
                continue
            if not in_mda and not _FIGURE_SENTENCE_RE.search(sentence):
                continue
            statements.append(
                ExtractedManagementStatement(
                    text=sentence,
                    references=refs,
                    provenance=_provenance(document_ulid, page, block.get("bbox")),
                )
            )
    return statements
