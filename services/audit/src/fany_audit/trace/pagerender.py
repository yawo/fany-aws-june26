"""Server-side PDF page rendering with highlights (AGENTS_20 §3).

The evidence gate: click a number → the actual source page renders with the
cited region highlighted, in < 1s from warm cache. This module turns a PDF page
+ bbox list into a PNG. PyMuPDF (``fitz``) is already in the environment (a
docling dependency), so this is no new install.

``DocumentSource`` is injected so the audit service can fetch the source PDF from
wherever it lives (ingestion/MinIO in production, an in-memory stub in tests)
without the renderer knowing about storage.

Rendered PNGs are cached behind :class:`PageCache` so the M13 gate ("< 1s from
warm cache") holds: in-process by default, MinIO when
``EVIDENCE_PAGE_CACHE=minio`` (shared across replicas, survives a restart).
"""

from __future__ import annotations

import threading
from typing import Any, Protocol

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


class PageCache(Protocol):
    """Cache for rendered page PNGs (the M13 warm-cache gate)."""

    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, png: bytes) -> None: ...


class InMemoryPageCache:
    """Bounded in-process PNG cache (dev/tests, single-replica default).

    # ponytail: FIFO eviction at ``max_entries``; an LRU only matters if the
    # working set of hot pages ever exceeds the bound.
    """

    def __init__(self, max_entries: int = 256) -> None:
        self._max = max_entries
        self._entries: dict[str, bytes] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        with self._lock:
            return self._entries.get(key)

    def put(self, key: str, png: bytes) -> None:
        with self._lock:
            if key not in self._entries and len(self._entries) >= self._max:
                self._entries.pop(next(iter(self._entries)))
            self._entries[key] = png


class MinioPageCache:
    """MinIO-backed PNG cache: warm across replicas and restarts.

    Cache semantics, not storage semantics: every failure (client missing,
    bucket unreachable, object absent) degrades to a miss/no-op so a broken
    cache can only ever cost a re-render, never a 500.
    """

    def __init__(self, bucket: str = "evidence-pages") -> None:  # pragma: no cover - infra
        self._bucket = bucket
        self._client: Any = None

    def _minio(self) -> Any:  # pragma: no cover - infra
        if self._client is not None:
            return self._client
        try:
            from fany_config import get_settings
            from minio import Minio

            settings = get_settings()
            client = Minio(
                settings.minio_endpoint,
                access_key=settings.minio_root_user,
                secret_key=settings.minio_root_password,
                secure=False,
            )
            if not client.bucket_exists(self._bucket):
                client.make_bucket(self._bucket)
            self._client = client
        except Exception:
            self._client = None
        return self._client

    def get(self, key: str) -> bytes | None:  # pragma: no cover - infra
        client = self._minio()
        if client is None:
            return None
        try:
            obj = client.get_object(self._bucket, key)
            try:
                return bytes(obj.read())
            finally:
                obj.close()
                obj.release_conn()
        except Exception:
            return None

    def put(self, key: str, png: bytes) -> None:  # pragma: no cover - infra
        client = self._minio()
        if client is None:
            return
        try:
            import io

            client.put_object(
                self._bucket, key, io.BytesIO(png), length=len(png), content_type="image/png"
            )
        except Exception:
            pass


def get_page_cache(backend: str | None = None) -> PageCache:
    """Page cache from ``EVIDENCE_PAGE_CACHE``: ``minio`` or in-memory default."""
    import os

    resolved = backend if backend is not None else os.environ.get("EVIDENCE_PAGE_CACHE", "")
    if resolved.lower() == "minio":
        return MinioPageCache()  # pragma: no cover - infra
    return InMemoryPageCache()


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


__all__ = [
    "Bbox",
    "DocumentSource",
    "InMemoryDocumentSource",
    "InMemoryPageCache",
    "MinioPageCache",
    "PageCache",
    "get_page_cache",
    "render_page_png",
]
