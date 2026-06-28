"""External signal ingestor (AGENTS_03).

Ingests a news/press item as an ``external_signal`` node. External signals are
either:
  - documents whose ``kind`` is ``news`` (ingested through AGENTS_01), or
  - raw text payloads supplied directly to the extraction pipeline.

The ingestor wraps the text in an :class:`ExtractedExternalSignal` carrying
provenance (source document ULID + page 1) so the linker can connect it to
line items via CONTRADICTS / EXPLAINS edges.
"""

from __future__ import annotations

from typing import Any

from fany_graph.extraction.footnote import find_references
from fany_graph.extraction.models import (
    ExtractedExternalSignal,
    ExtractedLineItem,
    Provenance,
)


def extract_external_signal(
    payload: dict[str, Any],
    *,
    document_ulid: str,
    line_items: list[ExtractedLineItem],
    source: str = "news",
    url: str | None = None,
) -> ExtractedExternalSignal | None:
    """Build an external_signal node from a news/press payload.

    Returns None when the payload has no usable text. The title is the first
    non-empty text block (or a truncated body), and references are the line
    items mentioned in the body so the linker can attempt CONTRADICTS edges.
    """
    blocks = list(payload.get("text_blocks") or [])
    body_parts = [
        str(b.get("text") or "").strip() for b in blocks if str(b.get("text") or "").strip()
    ]
    if not body_parts:
        return None
    title = body_parts[0][:120]
    body = "\n".join(body_parts)
    return ExtractedExternalSignal(
        title=title,
        text=body,
        source=source,
        url=url,
        provenance=Provenance(source_document_ulid=document_ulid, page=1),
    )


def external_references(
    signal: ExtractedExternalSignal, line_items: list[ExtractedLineItem]
) -> list[str]:
    """Return line items mentioned in the external signal body."""
    return find_references(signal.text, line_items)


__all__ = [
    "ExtractedExternalSignal",
    "extract_external_signal",
    "external_references",
]
