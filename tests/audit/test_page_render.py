"""test_page_render: source page → PNG with highlight (AGENTS_20 §3).

The evidence gate's visual half: click a number → the actual PDF page renders
server-side with the cited region highlighted.
"""

from __future__ import annotations

from fany_audit import InMemoryAuditStore, ProvenanceWalker, create_app
from fany_audit.trace import InMemoryDocumentSource, render_page_png
from fany_audit.trace.evidence import resolve_evidence  # noqa: F401 (kept for parity)
from fastapi.testclient import TestClient

from tests.audit.test_evidence import _StubGraph
from tests.audit.test_trace import DOC, _seed_extraction_chain


def _two_page_pdf() -> bytes:
    import fitz

    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text((72, 720), "page one")
    p2 = doc.new_page()
    p2.insert_text((72, 720), "Wirecard 2017 — third-party acquirer")
    return doc.tobytes()


def test_render_page_png_with_highlight() -> None:
    png = render_page_png(_two_page_pdf(), 2, highlights=[(70.0, 710.0, 400.0, 730.0)])
    assert png[:4] == b"\x89PNG"
    # Highlighted render is larger than the same page with no overlay.
    plain = render_page_png(_two_page_pdf(), 2)
    assert len(png) >= len(plain)


def test_render_out_of_range_page() -> None:
    import pytest

    with pytest.raises(IndexError):
        render_page_png(_two_page_pdf(), 99)


def test_render_non_pdf() -> None:
    import pytest

    with pytest.raises(ValueError):
        render_page_png(b"not a pdf", 1)


def test_endpoint_renders_evidence_page() -> None:
    store = InMemoryAuditStore()
    _seed_extraction_chain(store)
    walker = ProvenanceWalker(store, graph=_StubGraph())  # type: ignore[arg-type]
    docs = InMemoryDocumentSource({DOC: _two_page_pdf()})
    client = TestClient(create_app(store=store, walker=walker, documents=docs))

    # The stub graph puts LINE_ITEM's evidence on DOC page 4; render page 2 here
    # (the highlight simply won't match, but the page still renders).
    r = client.get(f"/evidence/document/{DOC}/page/2")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content[:4] == b"\x89PNG"


def test_endpoint_unknown_document_404() -> None:
    store = InMemoryAuditStore()
    client = TestClient(create_app(store=store, documents=InMemoryDocumentSource()))
    assert client.get("/evidence/document/nope/page/1").status_code == 404


# ---- warm-cache gate (Fable review P2 #14 / M13 "<1s from warm cache") -----


def test_repeat_render_served_from_cache_under_one_second() -> None:
    import time

    store = InMemoryAuditStore()
    _seed_extraction_chain(store)
    walker = ProvenanceWalker(store, graph=_StubGraph())  # type: ignore[arg-type]

    class _CountingDocs(InMemoryDocumentSource):
        calls = 0

        def get_pdf(self, document_id: str):
            type(self).calls += 1
            return super().get_pdf(document_id)

    docs = _CountingDocs({DOC: _two_page_pdf()})
    client = TestClient(create_app(store=store, walker=walker, documents=docs))

    first = client.get(f"/evidence/document/{DOC}/page/2")
    assert first.status_code == 200
    start = time.monotonic()
    second = client.get(f"/evidence/document/{DOC}/page/2")
    elapsed = time.monotonic() - start
    assert second.status_code == 200
    assert second.content == first.content
    assert _CountingDocs.calls == 1  # warm hit never touched the PDF
    assert elapsed < 1.0  # the M13 gate, asserted on the warm path


def test_cache_key_isolates_highlighted_from_plain_render() -> None:
    from fany_audit.trace import InMemoryPageCache

    cache = InMemoryPageCache(max_entries=2)
    cache.put("doc/2/", b"plain")
    cache.put("doc/2/ADJ1", b"highlighted")
    assert cache.get("doc/2/") == b"plain"
    assert cache.get("doc/2/ADJ1") == b"highlighted"
    cache.put("doc/3/", b"evicts-oldest")  # bounded: FIFO at max_entries
    assert cache.get("doc/2/") is None
    assert cache.get("doc/2/ADJ1") == b"highlighted"
