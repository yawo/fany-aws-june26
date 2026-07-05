"""PLAN_ADDITION_2 gates on the assembled Wirecard fixture (AGENTS_20–26).

The hermetic full-pipeline ``wirecard_run`` fixture stitches AGENTS_01→09
in-process on the seeded Wirecard dataset — the same gate harness as the M9
release proof. These tests exercise each PLAN_ADDITION_2 gate against that real
run:

- **AGENTS_20**: the related-party flag resolves to the actual annual-report
  page, which renders as a highlighted PNG; the pack carries source footnotes.
- **AGENTS_21/22**: cited answers + a sourced management-meeting pack.
- **AGENTS_23**: a v1→v2 diff + delta memo.
- **AGENTS_24**: a screening 2-pager with the NOT-FULL-FDD disclaimer.
- **AGENTS_25**: benchmark observations accrue anonymously + a percentile chip.
- **AGENTS_26**: French pack, living Excel, watermarked expiring share link.
"""

from __future__ import annotations

import io

import pytest
from fany_audit.trace import (
    InMemoryDocumentSource,
    ProvenanceWalker,
    render_page_png,
    resolve_evidence,
)
from pypdf import PdfReader

from tests.e2e.conftest import DEAL_ID, _GraphClientForTrace

pytestmark = pytest.mark.integration


def _make_pdf(pages: int) -> bytes:
    import fitz

    doc = fitz.open()
    for i in range(pages):
        p = doc.new_page()
        p.insert_text((72, 720), f"Wirecard annual report — page {i + 1}")
    return doc.tobytes()


def _flatten_pdf_text(pdf: bytes) -> str:
    return " ".join(
        " ".join((p.extract_text() or "").split()) for p in PdfReader(io.BytesIO(pdf)).pages
    )


# ---- AGENTS_20: evidence drill-down + page render -------------------------


def test_gate_agents20_flag_resolves_to_source_page_and_renders(
    wirecard_run, audit_store, registry
) -> None:
    af = wirecard_run["adjusted_financials"]
    walker = ProvenanceWalker(audit_store, graph=_GraphClientForTrace(registry))

    flag = next(f for f in af.flags if f.category == "related_party_concentration")
    ev = resolve_evidence(walker, flag.target_ulid)

    # The flag is defensible back to a real source document + page.
    assert ev.source_refs, "related-party flag has no source evidence"
    ref = ev.source_refs[0]
    assert ref.document_id.startswith("01J0DOCWIRE")
    assert ref.page is not None and ref.page >= 1

    # ...and that actual page renders server-side as a PNG (< 1s target).
    docs = InMemoryDocumentSource({ref.document_id: _make_pdf(ref.page + 1)})
    highlights = [ref.bbox] if ref.bbox else []
    png = render_page_png(docs.get_pdf(ref.document_id), ref.page, highlights=highlights)
    assert png[:4] == b"\x89PNG"


def test_gate_agents20_pack_carries_source_footnotes(wirecard_run) -> None:
    ctx = wirecard_run["output_context"]
    text = _flatten_pdf_text(wirecard_run["rendered"].analysis_pack_pdf)
    ref = next(
        (
            r
            for row in ctx.adjustments
            for r in row.source_refs
            if getattr(r, "page", None) is not None
        ),
        None,
    )
    assert ref is not None, "analysis pack context has no page-aware source ref"
    # Chaseable short code + page inline; the raw ULID lives only in the legend.
    assert "[D1 p." in text
    assert f"p.{ref.page}" in text
    assert f"[{ref.document_id}]" not in text
    assert ref.document_id in text  # resolvable audit entity in the source-document legend


# ---- AGENTS_22: management meeting pack -----------------------------------


def test_gate_agents22_meeting_pack_has_sourced_questions(wirecard_run) -> None:
    from fany_output.generators import meeting_pack_pdf

    pdf = meeting_pack_pdf(wirecard_run["output_context"])
    text = _flatten_pdf_text(pdf)
    assert "Management Meeting Pack" in text
    assert "Question to ask management" in text
    assert "[D1 p." in text  # each question carries a page-aware source footnote


# ---- AGENTS_23: delta memo -------------------------------------------------


def test_gate_agents23_diff_and_delta_memo(wirecard_run) -> None:
    from fany_config import diff_analyses
    from fany_output.generators import delta_memo_pdf

    v1 = wirecard_run["adjusted_financials"]
    # v2: a later drip resolves one flag and moves adjusted EBITDA.
    v2 = v1.model_copy(deep=True)
    dropped = v2.flags.pop() if v2.flags else None
    if v2.adjusted.ebitda is not None:
        v2.adjusted.ebitda -= 500.0

    diff = diff_analyses(v1, v2, from_version=1, to_version=2)
    if dropped is not None:
        assert any(f.category == dropped.category for f in diff.flags_closed)
    text = _flatten_pdf_text(delta_memo_pdf(diff))
    assert "Delta Memo" in text


# ---- AGENTS_24: screening 2-pager -----------------------------------------


def test_gate_agents24_screening_disclaimer(wirecard_run) -> None:
    from fany_output.generators import screening_pdf

    text = _flatten_pdf_text(screening_pdf(wirecard_run["output_context"]))
    assert "SCREENING — NOT FULL FDD" in text
    assert "what was NOT analysed" in text
    assert "[D1 p." in text


# ---- AGENTS_25: benchmark accrual + chip ----------------------------------


def test_gate_agents25_benchmarks_accrue_anonymously(wirecard_run) -> None:
    from fany_config import benchmark_observations
    from fany_rules.benchmarks import InMemoryBenchmarkStore

    af = wirecard_run["adjusted_financials"]
    adjustments = [a.model_dump(mode="json") for a in af.adjustments]
    reported = af.reported.ebitda or 1000.0
    obs = benchmark_observations(
        adjustments, reported_ebitda=reported, sector="payments", size_band="1b+"
    )
    assert obs, "Wirecard run produced no benchmark observations"
    store = InMemoryBenchmarkStore()
    from fany_config import BenchmarkSource

    for key, value in obs:
        # No company name anywhere in the recorded key (anonymised by construction).
        assert "wirecard" not in " ".join(key.as_tuple()).lower()
        store.record(key, value, BenchmarkSource.ENGAGEMENT)
    # The distribution is queryable for the bucket we just wrote.
    assert store.get(obs[0][0]).n >= 1


# ---- AGENTS_26: French pack + living Excel + share link -------------------


def test_gate_agents26_french_meeting_pack(wirecard_run) -> None:
    from fany_output.generators import meeting_pack_pdf

    text = _flatten_pdf_text(meeting_pack_pdf(wirecard_run["output_context"], language="fr"))
    assert "Dossier de réunion de direction" in text


def test_gate_agents26_living_excel_has_formula_chain(wirecard_run) -> None:
    from fany_models.excel_export import export_lbo
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(export_lbo(wirecard_run["lbo_result"])))
    ws = wb["Live LBO"]
    assert ws["B12"].value == "=B3*B4"  # entry EV recomputes from the entry multiple
    assert ws["B17"].value == "=B16^(1/B9)-1"  # IRR from MOIC + hold


def test_gate_agents26_watermarked_expiring_share_link(wirecard_run, pack_store) -> None:
    from fany_output.sharing import ShareStore, watermark_pdf

    one_pager = pack_store.get(wirecard_run["pack_urls"]["one_page_pdf_url"])
    store = ShareStore()
    link = store.create(
        DEAL_ID, artifact="one_page", recipient_email="lender@bank.com", expires_in_days=7
    )
    # A live token serves a watermarked PDF and logs the access...
    assert store.resolve(link.token) is not None
    stamped = watermark_pdf(one_pager, f"{link.recipient_email} · {DEAL_ID}")
    assert stamped[:4] == b"%PDF"
    assert len(store.accesses(link.id)) == 1
    # ...and revocation kills it.
    assert store.revoke(DEAL_ID, link.id)
    assert store.resolve(link.token) is None
