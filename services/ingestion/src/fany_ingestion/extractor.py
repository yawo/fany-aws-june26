"""Document extraction.

Primary path: Docling (PDF/Excel/images -> structured JSON with text blocks,
tables, page refs). When Docling is unavailable or a format is unsupported, we
fall back to a pypdf-based text extractor so the pipeline still produces a
usable payload. The fallback keeps tests hermetic and CI lightweight.
"""

from __future__ import annotations

import io
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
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
    # M7 additive key: normalized workbook records + exceptions for .xlsx
    # (and an explicit unsupported-format exception for .xls/.xlsm).
    reconciliation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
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
        if self.reconciliation is not None:
            payload["reconciliation"] = self.reconciliation
        return payload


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


@lru_cache(maxsize=2)
def _docling_converter(force_ocr: bool) -> Any:
    """One converter per OCR mode, built once per process.

    Building a converter loads the layout/table models (tens of seconds), so
    it must not happen per document. OCR uses RapidOCR pinned to the PP-OCRv4
    mobile models: Docling's default model choice fails to load with the
    installed rapidocr, which silently dropped every upload to the table-less
    pypdf fallback. ``FANY_DOCLING_OCR=0`` disables OCR (text-layer PDFs).
    ``force_ocr`` OCRs whole pages, for PDFs whose text layer lacks digits.
    """
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    use_ocr = force_ocr or os.environ.get("FANY_DOCLING_OCR", "1") != "0"
    options = PdfPipelineOptions(do_ocr=use_ocr)
    if use_ocr:
        from rapidocr.utils.typings import ModelType, OCRVersion  # type: ignore[import-untyped]

        params = {
            f"{stage}.{key}": value
            for stage in ("Det", "Rec", "Cls")
            for key, value in (
                ("ocr_version", OCRVersion.PPOCRV4),
                ("model_type", ModelType.MOBILE),
            )
        }
        options.ocr_options = RapidOcrOptions(
            backend="torch", force_full_page_ocr=force_ocr, rapidocr_params=params
        )
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )


def extract_with_docling(
    content: bytes,
    filename: str,
    *,
    page_range: tuple[int, int] | None = None,
    force_ocr: bool = False,
) -> tuple[list[TextBlock], list[Table], int]:
    """Docling text blocks + tables (with header rows and captions), page-numbered."""
    from docling_core.types.io import DocumentStream

    converter = _docling_converter(force_ocr)
    kwargs: dict[str, Any] = {"page_range": page_range} if page_range else {}
    result = converter.convert(DocumentStream(name=filename, stream=io.BytesIO(content)), **kwargs)
    doc = result.document
    blocks: list[TextBlock] = []
    tables: list[Table] = []
    # Statements are titled by a heading just above the table; prefer a real
    # section header, else the last short text line on the same page.
    header: tuple[int, str] | None = None
    short: tuple[int, str] | None = None
    for item, _level in doc.iterate_items():
        # Page provenance: docling exposes item.prov[0].page_no (1-based).
        page_no = 1
        prov = getattr(item, "prov", None) or []
        if prov:
            page_no = int(getattr(prov[0], "page_no", None) or getattr(prov[0], "page", 1) or 1)
        label = str(getattr(item, "label", "") or "")
        if label == "table":
            rows: list[list[str]] = []
            try:
                # The cell grid, row by row: header rows (periods, "Note",
                # scale) stay rows of their own. The dataframe export folded
                # the first data row into a two-level header ("…(in
                # TEUR).Umsatzerlöse", "2023.479.337"), so the top line of a
                # statement (usually revenue) was lost (REVIEW_OPUS_OCT C3).
                grid = cast("Any", item).data.grid
                rows = [[str(cell.text) for cell in row] for row in grid]
            except Exception:  # docling table parse is best-effort
                rows = []
            try:
                caption = cast("Any", item).caption_text(doc) or None
            except Exception:  # captions are optional
                caption = None
            for candidate in (header, short):
                if not caption and candidate and candidate[0] == page_no:
                    caption = candidate[1]
            tables.append(Table(rows=rows, page=page_no, caption=caption))
            continue
        text = getattr(item, "text", None)
        if text:
            blocks.append(TextBlock(text=text, page=page_no))
            if label in {"section_header", "title"}:
                header = (page_no, text)
            elif len(text) < 90:
                short = (page_no, text)
    pages = max([b.page for b in blocks] + [t.page for t in tables] + [1])
    return blocks, tables, pages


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

    # M7: workbooks go through the deterministic reconciliation parser,
    # never Docling guessing. Unknown shape / unsupported extension is
    # review-worthy (confidence 0), not a fake extracted success.
    if filename.lower().endswith((".xlsx", ".xls", ".xlsm")):
        from fany_diligence.workbook import parse_workbook

        parsed = parse_workbook(content, filename)
        confidence = (
            0.9 if parsed.records and not parsed.exceptions else 0.3 if parsed.records else 0.0
        )
        return ExtractionResult(
            kind="other",
            confidence=confidence,
            via="fany_diligence_xlsx" if parsed.supported_format else "fany_diligence_unsupported",
            reconciliation={
                "supported_format": parsed.supported_format,
                "document_sha256": parsed.document_sha256,
                "currency": parsed.currency,
                "scale": parsed.scale,
                "entity": parsed.entity,
                "records": [r.model_dump(mode="json") for r in parsed.records],
                "exceptions": [e.model_dump(mode="json") for e in parsed.exceptions],
            },
        )

    if _has_docling():
        try:
            text_blocks, tables, pages = extract_with_docling(content, filename)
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
