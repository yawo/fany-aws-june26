"""Document extraction.

Primary path: Docling (PDF/Excel/images -> structured JSON with text blocks,
tables, page refs), fully local. Optional backup: when Docling raises or
returns near-empty text, the Cohere parse model can re-extract the
document — only when the doc-parse slot is configured
(``FANY_DOC_PARSE_BASE_URL/_MODEL/_API_KEY``; deprecated
``AZURE_OPENAI_DOCUMENTINTELLIGENCE_ENDPOINT/_MODEL/_API_KEY`` alias
still works) and ``FANY_DOC_PARSE_FALLBACK`` is not disabled (enabled
by default when the slot/key is present). That path sends page images
to the configured provider (Azure AI Foundry route
``{origin}/providers/cohere/v2/parse``, model e.g.
``Cohere-parse-v5.1``); with no slot nothing ever leaves the
deployment. Results are stamped ``via="cohere_parse_fallback/..."``
so provenance stays explicit.
Last resort remains the pypdf text extractor (hermetic tests / light CI).
"""

from __future__ import annotations

import base64
import io
import logging
import mimetypes
import os
import re
import time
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


def _md_cell(value: object) -> str:
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def table_to_markdown(rows: list[list[str]], caption: str | None = None) -> str:
    """One extracted table as a GitHub-flavoured markdown table."""
    clean = [[_md_cell(c) for c in row] for row in rows if any(str(c).strip() for c in row)]
    if not clean:
        return ""
    width = max(len(r) for r in clean)
    clean = [r + [""] * (width - len(r)) for r in clean]
    lines = []
    if caption:
        lines += [f"**{_md_cell(caption)}**", ""]
    lines.append("| " + " | ".join(clean[0]) + " |")
    lines.append("| " + " | ".join("---" for _ in range(width)) + " |")
    lines += ["| " + " | ".join(r) + " |" for r in clean[1:]]
    return "\n".join(lines)


_YEAR = re.compile(r"^(?:19|20)\d{2}$")
_AMOUNT = re.compile(r"^\(?-?\d[\d\s.,]*\)?%?$")
_LETTERS = re.compile(r"[A-Za-zÀ-ÿ]{2,}")


def _segment_amounts(tokens: list[str], count: int) -> list[str] | None:
    """Split numeric tokens into exactly ``count`` amounts (French
    thousands use a space: ``38 400`` is one amount)."""
    if count <= 0 or len(tokens) < count:
        return None
    memo: dict[tuple[int, int], list[str] | None] = {}

    def rec(i: int, left: int) -> list[str] | None:
        if left == 0:
            return [] if i == len(tokens) else None
        if i >= len(tokens):
            return None
        key = (i, left)
        if key in memo:
            return memo[key]
        out: list[str] | None = None
        head = tokens[i].strip("()")
        int_part = re.split(r"[.,]", head.lstrip("-"))[0]
        if int_part.isdigit() and len(int_part) <= 3:
            j = i + 1
            while True:
                rest = rec(j, left - 1)
                if rest is not None:
                    out = [" ".join(tokens[i:j]), *rest]
                    break
                if j < len(tokens) and re.fullmatch(r"\d{3}", tokens[j]):
                    j += 1
                else:
                    break
        memo[key] = out
        return out

    return rec(0, count)


def _flat_tables(text: str) -> list[list[list[str]]]:
    """Statement tables from a flattened paragraph block.

    Docling joins a borderless statement into one paragraph (single
    spaces, no alignment) and reports tables=[] — the Nordwind demo
    shape. Anchor on >=2 bare year tokens, then read
    ``label + exactly len(years) amounts`` until prose ends the table.
    """
    tokens = text.split()
    tables: list[list[list[str]]] = []
    i = 0
    while i < len(tokens):
        if not _YEAR.match(tokens[i]):
            i += 1
            continue
        j = i
        while j < len(tokens) and _YEAR.match(tokens[j]):
            j += 1
        years = tokens[i:j]
        if len(years) < 2 or len(set(years)) != len(years):
            i = j
            continue
        rows: list[list[str]] = [["", *years]]
        k = j
        while k < len(tokens):
            label_tokens: list[str] = []
            while k < len(tokens) and not _AMOUNT.match(tokens[k]) and len(label_tokens) < 8:
                label_tokens.append(tokens[k])
                k += 1
            numeric: list[str] = []
            while (
                k < len(tokens)
                and _AMOUNT.match(tokens[k])
                and not (_YEAR.match(tokens[k]) and numeric)
            ):
                numeric.append(tokens[k])
                k += 1
            amounts = _segment_amounts(numeric, len(years)) if numeric else None
            label = " ".join(label_tokens).strip(" :")
            if amounts is None or not label or not _LETTERS.search(label) or label.endswith("."):
                break
            rows.append([label, *amounts])
        if len(rows) >= 3:
            tables.append(rows)
            i = k
        else:
            i = j
    return tables


def _aligned_tables(text: str) -> list[list[list[str]]]:
    """Statement tables from aligned text lines (label + 2+ values)."""
    tables: list[list[list[str]]] = []
    rows: list[list[str]] = []

    def flush() -> None:
        nonlocal rows
        if len([r for r in rows if len(r) > 1 and _LETTERS.search(r[0])]) >= 2:
            tables.append(rows)
        rows = []

    for line in text.splitlines():
        cells = [c.strip() for c in re.split(r"\t|\s{2,}", line.strip()) if c.strip()]
        is_header = len(cells) >= 2 and all(_YEAR.match(c) for c in cells)
        is_data = (
            len(cells) >= 3
            and _LETTERS.search(cells[0]) is not None
            and not _AMOUNT.match(cells[0])
            and sum(bool(_AMOUNT.match(c)) for c in cells[1:]) >= 2
        )
        if is_header:
            flush()
            rows = [["", *cells]]
        elif is_data:
            rows.append(cells)
        else:
            flush()
    flush()
    return tables


def text_tables(blocks: list[TextBlock]) -> list[Table]:
    """Reconstruct statement tables from text when extraction found none."""
    out: list[Table] = []
    for block in blocks:
        found = _aligned_tables(block.text) or _flat_tables(block.text)
        out.extend(Table(rows=r, page=block.page) for r in found)
    return out


def build_markdown(
    text_blocks: list[TextBlock],
    tables: list[Table],
    reconciliation: dict[str, Any] | None = None,
) -> str:
    """Readable markdown for the portal: prose + real tables, page by page.

    Cohere parse blocks already carry markdown tables, so tables parsed
    from the same page are not appended twice.
    """
    if not tables and text_blocks:
        # Borderless statements: Docling/pypdf give flat text, tables=[].
        # Reconstruct so the portal shows tables, not a wall of text.
        tables = text_tables(text_blocks)
    parts: list[str] = []
    pages = sorted({b.page for b in text_blocks} | {t.page for t in tables})
    for page in pages:
        blocks = [b.text.strip() for b in text_blocks if b.page == page and b.text.strip()]
        parts.extend(blocks)
        if any("|---" in b.replace(" ", "") for b in blocks):
            continue
        for table in tables:
            if table.page == page:
                md = table_to_markdown(table.rows, table.caption)
                if md:
                    parts.append(md)
    if not parts and reconciliation:
        records = reconciliation.get("records") or []
        if records:
            rows = [["Account", "Label", "Period", "Amount"]]
            for r in records[:200]:
                if isinstance(r, dict):
                    rows.append(
                        [
                            str(r.get("account") or r.get("account_code") or ""),
                            str(r.get("label") or r.get("name") or ""),
                            str(r.get("period") or ""),
                            str(r.get("amount") if r.get("amount") is not None else ""),
                        ]
                    )
            md = table_to_markdown(rows)
            if md:
                parts.append(md)
    return "\n\n".join(parts)


def payload_markdown(payload: dict[str, Any]) -> str:
    """Markdown for a stored payload, synthesising it for legacy payloads
    extracted before the markdown field existed."""
    existing = payload.get("markdown")
    if isinstance(existing, str) and existing.strip() and "|---" in existing.replace(" ", ""):
        return existing
    blocks = [
        TextBlock(text=str(b.get("text") or ""), page=int(b.get("page") or 1))
        for b in payload.get("text_blocks") or []
        if isinstance(b, dict)
    ]
    tables = [
        Table(
            rows=[[str(c) for c in row] for row in t.get("rows") or []],
            page=int(t.get("page") or 1),
            caption=t.get("caption"),
        )
        for t in payload.get("tables") or []
        if isinstance(t, dict)
    ]
    recon = payload.get("reconciliation")
    return build_markdown(blocks, tables, recon if isinstance(recon, dict) else None)


@dataclass
class ExtractionResult:
    text_blocks: list[TextBlock] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    pages: int = 0
    kind: str = "other"
    confidence: float = 0.0
    via: str = "fallback"
    # Native markdown when the extractor produces it (Docling
    # export_to_markdown); otherwise synthesised in to_dict().
    markdown: str | None = None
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
            "markdown": self.markdown
            or build_markdown(self.text_blocks, self.tables, self.reconciliation),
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
    return extract_with_docling_markdown(  # type: ignore[return-value]
        content, filename, page_range=page_range, force_ocr=force_ocr
    )


def extract_with_docling_markdown(
    content: bytes,
    filename: str,
    *,
    page_range: tuple[int, int] | None = None,
    force_ocr: bool = False,
) -> tuple[list[TextBlock], list[Table], int, str | None]:
    """Docling text blocks + tables (with header rows and captions), page-numbered,
    plus Docling's native markdown export (tables stay tables)."""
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
    markdown: str | None = None
    try:
        markdown = doc.export_to_markdown() or None
    except Exception:  # markdown is a display aid, never fatal
        markdown = None
    return blocks, tables, pages, markdown


# --- Cohere parse backup ----------------------------------------------------
# Wire (shape as specified for the Azure AI Foundry deployment; NOT yet
# verified live — probe keys were masked/truncated and Azure returned
# 401 invalid subscription key, so parsing below is defensive):
# POST {origin}/providers/cohere/v2/parse (generic hosts: {base}/v2/parse),
# auth Bearer + api-key header on Azure, body:
#   {"model": "Cohere-parse-v5.1",
#    "document": {"type": "image_url", "image_url": "data:image/png;base64,..."},
#    "output_format": "markdown"}
# Response: pages[] each with markdown ({"content": str} or plain str).
# Input is image-only, so PDFs are rendered page-by-page to PNG with
# PyMuPDF (already in the app image via the audit service; declared in
# this service's deps) and parsed one request per page, capped by
# FANY_DOC_PARSE_MAX_PAGES (default 50; truncation is logged, never
# silent). Office formats (.docx/.pptx) are NOT supported by this
# route and stay on the local path.
# Docling output below this many non-whitespace chars (and no tables)
# counts as near-empty and triggers the backup.
NEAR_EMPTY_CHARS = 50
DOC_PARSE_MAX_BYTES = 50 * 1024 * 1024
DOC_PARSE_DEFAULT_MAX_PAGES = 50
_DOC_PARSE_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".avif"}


class DocParseError(RuntimeError):
    """Cohere parse backup failed (status/transport/shape, never content)."""


def _doc_parse_slot() -> Any | None:
    """Resolved doc-parse slot from env, or None (unconfigured/partial).

    Env-direct (like the previous OCR backup) so extraction does not
    require full Settings; boot validation in fany-config still
    rejects partial triples. A partial triple here logs and disables
    the fallback rather than guessing.
    """
    from fany_config import slot_from_env
    from fany_config.provider_slots import PartialSlotError

    try:
        return slot_from_env("doc_parse")
    except PartialSlotError as exc:
        log.warning("doc-parse slot misconfigured (%s); fallback disabled", exc)
        return None


def _doc_parse_fallback_enabled() -> bool:
    if os.environ.get("FANY_DOC_PARSE_FALLBACK", "true").strip().lower() in {
        "0",
        "false",
        "no",
        "off",
    }:
        return False
    return _doc_parse_slot() is not None


def _doc_parse_supported(filename: str) -> bool:
    ext = os.path.splitext(filename.lower())[1]
    return ext == ".pdf" or ext in _DOC_PARSE_IMAGE_EXTS


def _parse_markdown_table(content: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in content.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cells and all(set(c) <= {"-", ":", " "} for c in cells):
            continue  # separator row
        rows.append(cells)
    return rows


def _render_pdf_pages(content: bytes, max_pages: int) -> tuple[list[bytes], int]:
    """Render PDF pages to PNG bytes (PyMuPDF). Returns (images, total)."""
    try:
        import fitz  # PyMuPDF
    except Exception as exc:
        raise DocParseError("PyMuPDF unavailable for PDF page rendering") from exc
    try:
        doc = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise DocParseError(f"cannot open PDF for rendering: {type(exc).__name__}") from exc
    total = len(doc)
    images: list[bytes] = []
    for idx in range(min(total, max_pages)):
        pix = doc.load_page(idx).get_pixmap(dpi=200)
        images.append(pix.tobytes("png"))
    if total > max_pages:
        log.warning(
            "cohere parse fallback: PDF has %d pages, parsing first %d (FANY_DOC_PARSE_MAX_PAGES)",
            total,
            max_pages,
        )
    return images, total


def _parse_one_image(
    slot: Any,
    image: bytes,
    mime: str,
    *,
    transport: Any,
    sleep: Callable[[float], None],
) -> str:
    """One Cohere v2 parse call for one page image -> markdown text."""
    import httpx

    data_uri = f"data:{mime};base64,{base64.b64encode(image).decode()}"
    payload = {
        "model": slot.model,
        "document": {"type": "image_url", "image_url": data_uri},
        "output_format": "markdown",
    }
    last_error = "unknown"
    response = None
    for attempt in (1, 2):  # one retry max, only on 429/5xx
        try:
            with httpx.Client(timeout=120.0, transport=transport) as client:
                response = client.post(slot.endpoint(), json=payload, headers=slot.headers())
        except httpx.HTTPError as exc:
            raise DocParseError(f"transport error: {type(exc).__name__}") from exc
        if response.status_code == 200:
            break
        last_error = f"HTTP {response.status_code}"
        if response.status_code not in (429,) and response.status_code < 500:
            raise DocParseError(last_error)
        if attempt == 1:
            sleep(2.0)
    else:
        raise DocParseError(last_error)
    assert response is not None
    try:
        data = response.json()
    except Exception as exc:
        raise DocParseError("malformed response") from exc
    # Defensive shape handling (unverified live): pages[].markdown may
    # be {"content": str} or a plain string; a top-level
    # markdown/content string is also accepted.
    texts: list[str] = []
    if isinstance(data, dict):
        for page in data.get("pages") or []:
            if not isinstance(page, dict):
                continue
            markdown = page.get("markdown")
            if isinstance(markdown, dict):
                texts.append(str(markdown.get("content") or ""))
            elif markdown:
                texts.append(str(markdown))
        if not texts:
            top = data.get("markdown") or data.get("content")
            if isinstance(top, dict):
                texts.append(str(top.get("content") or ""))
            elif top:
                texts.append(str(top))
    joined = "\n\n".join(t for t in texts if t.strip())
    if not joined.strip():
        raise DocParseError("empty parse result")
    return joined


def extract_with_cohere_parse(
    content: bytes,
    filename: str,
    *,
    transport: Any = None,
    sleep: Callable[[float], None] = time.sleep,
    slot: Any = None,
) -> tuple[list[TextBlock], list[Table], int]:
    """Cohere parse extraction. Raises DocParseError on any failure.

    Images parse in one call; PDFs render to page images first (one
    call per page, capped). Document content and the API key are
    never logged.
    """
    resolved = slot if slot is not None else _doc_parse_slot()
    if resolved is None:
        raise DocParseError("doc-parse slot not configured")
    if len(content) > DOC_PARSE_MAX_BYTES:
        raise DocParseError("document exceeds doc-parse 50 MB limit")
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".pdf":
        try:
            max_pages = int(os.environ.get("FANY_DOC_PARSE_MAX_PAGES", DOC_PARSE_DEFAULT_MAX_PAGES))
        except ValueError:
            max_pages = DOC_PARSE_DEFAULT_MAX_PAGES
        images, total_pages = _render_pdf_pages(content, max(1, max_pages))
        page_images = [(img, "image/png") for img in images]
    elif ext in _DOC_PARSE_IMAGE_EXTS:
        mime = mimetypes.guess_type(filename)[0] or "image/png"
        page_images = [(content, mime)]
        total_pages = 1
    else:
        raise DocParseError(f"unsupported format for doc-parse: {ext or filename}")
    blocks: list[TextBlock] = []
    tables: list[Table] = []
    for page_no, (image, mime) in enumerate(page_images, start=1):
        markdown = _parse_one_image(resolved, image, mime, transport=transport, sleep=sleep)
        blocks.append(TextBlock(text=markdown, page=page_no))
        rows = _parse_markdown_table(markdown)
        if rows:
            tables.append(Table(rows=rows, page=page_no))
    if not blocks:
        raise DocParseError("empty parse result")
    log.info(
        "cohere parse fallback ok: pages=%d/%d blocks=%d tables=%d",
        len(blocks),
        total_pages,
        len(blocks),
        len(tables),
    )
    return blocks, tables, total_pages


def _near_empty(blocks: list[TextBlock], tables: list[Table]) -> bool:
    if tables:
        return False
    return sum(len(b.text.strip()) for b in blocks) < NEAR_EMPTY_CHARS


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
    markdown: str | None = None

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

    docling_error: Exception | None = None
    if _has_docling():
        try:
            _docling: tuple[Any, ...] = extract_with_docling(content, filename)
            text_blocks, tables, pages = _docling[0], _docling[1], _docling[2]
            markdown = _docling[3] if len(_docling) > 3 else None
            via = "docling"
        except Exception as exc:  # docling optional; backups below
            docling_error = exc
            log.warning("docling extraction failed (%s)", type(exc).__name__)

    # Cohere parse backup: only on Docling failure / near-empty output,
    # only when the doc-parse slot is configured (document egress, see
    # module doc) and FANY_DOC_PARSE_FALLBACK is not disabled.
    if (
        (docling_error is not None or _near_empty(text_blocks, tables))
        and _doc_parse_supported(filename)
        and _doc_parse_fallback_enabled()
    ):
        try:
            text_blocks, tables, pages = extract_with_cohere_parse(content, filename)
            markdown = None  # blocks already carry Cohere markdown
            via = "cohere_parse_fallback"
            docling_error = None
        except DocParseError as exc:
            log.warning("cohere parse fallback failed (%s)", exc)
            if docling_error is not None:
                # Fail closed on the original error rather than an empty
                # "success" when both extractors failed.
                raise docling_error from exc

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
        markdown=markdown,
    )
