"""Server-side PDF page rendering with highlights (AGENTS_20 §3).

The evidence gate: click a number → the actual source page renders with the
cited region highlighted, in < 1s from warm cache. This module turns a PDF page
+ bbox list into a PNG. PyMuPDF (``fitz``) is already in the environment (a
docling dependency), so this is no new install.

``DocumentSource`` is injected so the audit service can fetch the source PDF from
wherever it lives (ingestion/MinIO in production, an in-memory stub in tests)
without the renderer knowing about storage.

# ponytail: render on demand + let the HTTP layer cache the PNG in MinIO; only
# add an in-process LRU if profiling shows the cold render misses the <1s SLA.
"""

from __future__ import annotations

from typing import Protocol

Bbox = tuple[float, float, float, float]


class DocumentSource(Protocol):
    """Fetch the raw PDF bytes for a document ULID (None if unknown)."""

    def get_pdf(self, document_id: str) -> bytes | None: ...


class InMemoryDocumentSource:
    """Hermetic document source (tests / dev)."""

    def __init__(self, docs: dict[str, bytes] | None = None) -> None:
        self._docs = dict(docs or {})

    def put(self, document_id: str, pdf: bytes) -> None:
        self._docs[document_id] = pdf

    def get_pdf(self, document_id: str) -> bytes | None:
        return self._docs.get(document_id)


def render_page_png(
    pdf: bytes, page_number: int, *, highlights: list[Bbox] | None = None, dpi: int = 120
) -> bytes:
    """Render page ``page_number`` (1-indexed) to a PNG, drawing highlight boxes.

    Bboxes are in PDF points ``(x0, y0, x1, y1)``. Raises ``IndexError`` when the
    page is out of range and ``ValueError`` when the bytes are not a PDF.
    """
    import fitz  # PyMuPDF

    try:
        doc = fitz.open(stream=pdf, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"not a valid PDF: {exc}") from exc
    with doc:
        if not (1 <= page_number <= doc.page_count):
            raise IndexError(f"page {page_number} out of range (1..{doc.page_count})")
        page = doc[page_number - 1]
        for box in highlights or []:
            rect = fitz.Rect(*box)
            page.draw_rect(
                rect, color=(1, 0.75, 0), fill=(1, 0.9, 0.2), fill_opacity=0.3, width=1.2
            )
        pix = page.get_pixmap(dpi=dpi)
        png: bytes = pix.tobytes("png")
    return png


__all__ = ["Bbox", "DocumentSource", "InMemoryDocumentSource", "render_page_png"]
