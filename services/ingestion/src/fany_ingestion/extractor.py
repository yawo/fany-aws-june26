"""Document extraction.

Primary path: Docling (PDF/Excel/images -> structured JSON with text blocks,
tables, page refs). When Docling is unavailable or a format is unsupported, we
fall back to a pypdf-based text extractor so the pipeline still produces a
usable payload. The fallback keeps tests hermetic and CI lightweight.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from fany_ingestion.classifier import classify
from fany_ingestion.models import DOCUMENT_KINDS

log = logging.getLogger("fany_ingestion.extractor")


@dataclass
class TextBlock:
    text: str
    page: int
    bbox: tuple[float, float, float, float] | None = None


@dataclass
class Table:
    rows: list[list[str]]
    page: int
    caption: str | None = None


@dataclass
class ExtractionResult:
    text_blocks: list[TextBlock] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    pages: int = 0
    kind: str = "other"
    confidence: float = 0.0
    via: str = "fallback"

    def to_dict(self) -> dict[str, Any]:
        return {
            "text_blocks": [
                {"text": b.text, "page": b.page, "bbox": list(b.bbox) if b.bbox else None}
                for b in self.text_blocks
            ],
            "tables": [{"rows": t.rows, "page": t.page, "caption": t.caption} for t in self.tables],
            "pages": self.pages,
            "kind": self.kind,
            "confidence": self.confidence,
            "via": self.via,
        }


def _has_docling() -> bool:
    try:
        import docling  # noqa: F401
        from docling.document_converter import DocumentConverter  # noqa: F401

        return True
    except Exception:  # optional dep; missing in dev/CI
        return False


def _extract_with_pypdf(content: bytes) -> tuple[list[TextBlock], int]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    blocks: list[TextBlock] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            blocks.append(TextBlock(text=text, page=idx))
    return blocks, len(reader.pages)


def _extract_with_docling(
    content: bytes, filename: str
) -> tuple[list[TextBlock], list[Table], int]:
    from docling.document_converter import DocumentConverter
    from docling_core.types.io import DocumentStream

    converter = DocumentConverter()
    result = converter.convert(DocumentStream(name=filename, stream=io.BytesIO(content)))
    doc = result.document
    blocks: list[TextBlock] = []
    tables: list[Table] = []
    for item, _level in doc.iterate_items():
        # Page provenance: docling exposes item.prov[0].page (1-based).
        page_no = 1
        prov = getattr(item, "prov", None) or []
        if prov:
            page_no = int(getattr(prov[0], "page", 1) or 1)
        label = getattr(item, "label", "") or ""
        if label == "table":
            rows: list[list[str]] = []
            caption: str | None = None
            try:
                data = cast("Any", item).export_to_dataframe()
                # The header row (periods, "Note", scale) lives in the
                # dataframe's columns; without it the statement parser cannot
                # map columns to fiscal years (REVIEW_OPUS_OCT C3).
                header = [str(c) for c in data.columns]
                if any(not h.isdigit() for h in header):
                    rows.append(header)
                rows.extend([str(c) for c in row] for row in data.values.tolist())
            except Exception:  # docling table parse is best-effort
                rows = []
            try:
                caption = cast("Any", item).caption_text(doc) or None
            except Exception:  # captions are optional
                caption = None
            tables.append(Table(rows=rows, page=page_no, caption=caption))
        else:
            text = getattr(item, "text", None)
            if text:
                blocks.append(TextBlock(text=text, page=page_no))
    return blocks, tables, max((b.page for b in blocks), default=1)


def extract(
    content: bytes,
    filename: str,
    *,
    classify_text: bool = True,
    llm_fallback: Callable[[str], tuple[str, float]] | None = None,
) -> ExtractionResult:
    """Extract structured content from ``content``.

    Docling is preferred; pypdf is the deterministic fallback for tests and
    environments without the Docling models.
    """
    text_blocks: list[TextBlock] = []
    tables: list[Table] = []
    pages = 0
    via = "fallback"

    if _has_docling():
        try:
            text_blocks, tables, pages = _extract_with_docling(content, filename)
            via = "docling"
        except Exception as exc:  # docling optional; fall back to pypdf
            log.warning("docling extraction failed (%s); falling back to pypdf", exc)

    if not text_blocks and filename.lower().endswith(".pdf"):
        text_blocks, pages = _extract_with_pypdf(content)
        via = "pypdf"

    kind = "other"
    confidence = 0.0
    classifier_via = "fallback"
    if classify_text and text_blocks:
        joined = "\n".join(b.text for b in text_blocks[:20])
        classification = classify(joined, llm_fallback=llm_fallback)
        kind = classification.kind
        confidence = classification.confidence
        classifier_via = classification.via
    if kind not in DOCUMENT_KINDS:
        kind = "other"

    return ExtractionResult(
        text_blocks=text_blocks,
        tables=tables,
        pages=pages,
        kind=kind,
        confidence=confidence,
        via=f"{via}/{classifier_via}",
    )
