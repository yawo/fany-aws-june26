"""Statement parser (AGENTS_03).

Extracts balance sheet, P&L, and cash-flow line items from Docling JSON
emitted by AGENTS_01. The Docling payload (see
:mod:`fany_ingestion.extractor`) is::

    {
      "text_blocks": [{"text": str, "page": int, "bbox": [..]}],
      "tables":       [{"rows": [[str,...],...], "page": int, "caption": str|None}],
      "pages": int,
      "kind": str,
      "confidence": float,
      "via": str,
    }

The parser walks tables looking for ``(label, value)`` pairs, normalises each
label via AGENTS_02's IFRS service, and emits :class:`ExtractedLineItem`
records with page-level provenance. Statement kind is inferred from the
document kind + table caption keywords.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from fany_graph.extraction.models import (
    ExtractedLineItem,
    ExtractionOutput,
    Provenance,
)
from fany_graph.ifrs import IFRSNormaliser

log = logging.getLogger("fany_graph.extraction.statement")

#: Regex for a number with optional thousands separators + currency.
_NUMBER_RE = re.compile(r"-?\d{1,3}(?:[.,\s]\d{3})*(?:[.,]\d+)?|-?\d+(?:[.,]\d+)?")

#: Caption keywords -> statement kind (AGENTS_02 statement kinds).
_CAPTION_KIND: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"balance\s+sheet|bilan|bilanz", re.I), "bs"),
    (re.compile(r"profit\s+(?:and|&)\s+loss|income\s+statement|r[e\u00e9]sultat", re.I), "pl"),
    (re.compile(r"cash\s+flow|tr[e\u00e9]sorerie", re.I), "cf"),
]


def infer_statement_kind(doc_kind: str, caption: str | None) -> str:
    """Infer the statement kind (bs|pl|cf) from doc kind + caption keywords."""
    text = (caption or "").strip()
    for pattern, kind in _CAPTION_KIND:
        if pattern.search(text):
            return kind
    return "pl"


def _clean_value(raw: str) -> float | None:
    """Parse a numeric string into a float, or None if not numeric."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    text = re.sub(r"[\u20ac$\u00a3\u00a5\s]", "", text)
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        if re.match(r"^-?\d+(,\d{1,2})$", text):
            text = text.replace(",", ".")
        else:
            text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def parse_line_item_pairs(rows: list[list[str]]) -> list[tuple[str, float | None]]:
    """Extract ``(label, value)`` pairs from a statement table.

    A row is a line item when the first cell is non-numeric text and at least
    one other cell parses as a number. Empty rows are skipped.
    """
    pairs: list[tuple[str, float | None]] = []
    for row in rows:
        if not row:
            continue
        cells = [str(c).strip() for c in row if str(c).strip()]
        if len(cells) < 2:
            continue
        label = cells[0]
        if _clean_value(label) is not None:
            continue
        value: float | None = None
        for cell in cells[1:]:
            parsed = _clean_value(cell)
            if parsed is not None:
                value = parsed
                break
        pairs.append((label, value))
    return pairs


def parse_statement(
    payload: dict[str, Any],
    *,
    document_ulid: str,
    deal_id: str | None,
    jurisdiction: str,
    ifrs: IFRSNormaliser,
) -> list[ExtractedLineItem]:
    """Parse statement tables into IFRS-normalised line items.

    Returns one :class:`ExtractedLineItem` per ``(label, value)`` pair found
    in the document's tables, each carrying the page reference of its table.
    """
    tables = payload.get("tables") or []
    items: list[ExtractedLineItem] = []
    doc_kind = str(payload.get("kind") or "other")
    for table in tables:
        rows = table.get("rows") or []
        page = int(table.get("page") or 1)
        caption = table.get("caption")
        statement_kind = infer_statement_kind(doc_kind, caption)
        for label, value in parse_line_item_pairs(rows):
            result = ifrs.normalise(label, jurisdiction, statement_kind)
            items.append(
                ExtractedLineItem(
                    reported_label=label,
                    canonical_ifrs=result.canonical_ifrs,
                    ifrs_confidence=result.confidence,
                    ifrs_rule_id=result.rule_id,
                    ifrs_status=result.status,
                    ifrs_via=result.via,
                    value=value,
                    currency="EUR",
                    statement_kind=statement_kind,
                    jurisdiction=jurisdiction,
                    provenance=Provenance(
                        source_document_ulid=document_ulid,
                        page=page,
                    ),
                )
            )
    return items


def to_extraction_output(
    payload: dict[str, Any],
    *,
    document_ulid: str,
    deal_id: str | None,
    jurisdiction: str,
    ifrs: IFRSNormaliser,
) -> ExtractionOutput:
    """Build an :class:`ExtractionOutput` from a Docling payload + IFRS service."""
    line_items = parse_statement(
        payload,
        document_ulid=document_ulid,
        deal_id=deal_id,
        jurisdiction=jurisdiction,
        ifrs=ifrs,
    )
    statement_kind = infer_statement_kind(str(payload.get("kind") or "other"), None)
    return ExtractionOutput(
        document_ulid=document_ulid,
        deal_id=deal_id,
        kind=str(payload.get("kind") or "other"),
        jurisdiction=jurisdiction,
        statement_kind=statement_kind,
        line_items=line_items,
    )
